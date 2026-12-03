# chessmate_llm : conversation en français avec un LLM local (Ollama)

Chaîne complète :

```
micro -> chessmate_voice (Whisper fr) --/chessmate/asr/text--> chessmate_llm --HTTP LAN--> Ollama (Alienware, GPU)
                                                                     |
                                     /chessmate/llm/reply  <---------+  (texte, balises retirées)
                                     /chessmate/llm/actions <--------+  (JSON, ex. [{"cmd":"nod"}])
```

Aucun service payant, aucune dépendance pip : le noeud parle à Ollama en HTTP avec la bibliothèque standard Python.

**Format d'entrée** : `chessmate_voice` publie un JSON `{"text", "confidence", ..., "final"}`. Le noeud en extrait
`text`. Il n'y a pas de résultats partiels en streaming ; seul un énoncé de plus de 8 s est coupé en morceaux
(`"final": false`), que le noeud recolle avant d'appeler le LLM (envoi du morceau seul si la suite n'arrive pas
dans `partial_timeout_s`). Du texte brut est aussi accepté, pratique pour les tests avec `ros2 topic pub`.

---

## 1. Installer Ollama sur l'Alienware (Windows)

1. Télécharger et installer Ollama : https://ollama.com/download/windows
2. Ouvrir un **PowerShell** et télécharger le modèle :
   ```powershell
   ollama pull mistral          # ~4,4 Go, très bon en français, tient sur 6-8 Go de VRAM
   ollama run mistral "Présente-toi en une phrase."
   ```
   Alternatives (changer `model:` dans le YAML) :
   - `qwen3:8b` : plus « intelligent », mettre aussi `think: "false"` sinon il réfléchit longtemps avant de répondre.
   - `mistral-nemo` (12B) si la carte a au moins 12 Go de VRAM.
3. Vérifier que le GPU est utilisé : `ollama ps` doit afficher `100% GPU`.

## 2. Exposer Ollama sur le réseau du robot

Par défaut Ollama n'écoute que sur `127.0.0.1`. Il faut qu'il écoute sur toutes les interfaces :

1. **Quitter Ollama** (icône dans la barre des tâches -> Quit).
2. Créer la variable d'environnement utilisateur, dans PowerShell :
   ```powershell
   setx OLLAMA_HOST "0.0.0.0:11434"
   ```
   (ou : Paramètres -> « Modifier les variables d'environnement pour votre compte » -> Nouvelle -> `OLLAMA_HOST` = `0.0.0.0:11434`)
3. Relancer Ollama depuis le menu Démarrer.
4. Ouvrir le port dans le pare-feu, dans un PowerShell **administrateur** :
   ```powershell
   New-NetFirewallRule -DisplayName "Ollama LAN" -Direction Inbound -Protocol TCP -LocalPort 11434 -RemoteAddress 192.168.10.0/24 -Action Allow
   ```
   (`-RemoteAddress` limite l'accès au réseau du robot.)
5. Noter l'IP de l'Alienware sur le réseau 192.168.10.x : `ipconfig`. Idéalement, lui donner une IP fixe.

> Le réseau Wi-Fi/Ethernet doit être en profil **Privé** dans Windows, sinon certaines règles sont ignorées.

**Test depuis le robot** (ou n'importe quel PC du réseau) :
```bash
curl http://192.168.10.50:11434/api/tags        # remplacer par l'IP de l'Alienware
```
Une liste JSON des modèles doit s'afficher.

## 3. Installer le package dans le workspace

Le package est dans `ros2_ws/src/chessmate_llm/`, à côté de `chessmate_voice` (branche `feature/llm-chat-1stTRY`).

```bash
cd ~/ros2_ws
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-select chessmate_voice chessmate_llm
source install/setup.bash
```

**Avant de lancer** : mettre l'IP de l'Alienware dans `config/llm_params.yaml` (`ollama_host`, vide par défaut :
le noeud refuse de démarrer tant qu'il n'est pas rempli), ou la passer au lancement avec `ollama_host:=...`.
Avec `--symlink-install`, le YAML peut être modifié sans reconstruire.

## 4. Lancer

Chaîne complète (micro + Whisper + LLM) :
```bash
ros2 launch chessmate_llm chat.launch.py
ros2 launch chessmate_llm chat.launch.py ollama_host:=http://192.168.10.50:11434   # sans toucher au YAML
```

LLM seul :
```bash
ros2 launch chessmate_llm llm.launch.py
ros2 launch chessmate_llm llm.launch.py ollama_host:=http://192.168.10.50:11434
# ou avec un autre fichier de paramètres :
ros2 launch chessmate_llm llm.launch.py params_file:=/chemin/vers/mes_params.yaml
# ou sans launch, en surchargeant un paramètre :
ros2 run chessmate_llm llm_node --ros-args --params-file src/chessmate_llm/config/llm_params.yaml -p ollama_host:=http://192.168.10.42:11434
```

Test express de la liaison sans ROS :
```bash
ros2 run chessmate_llm ollama_cli --host http://<IP_ALIENWARE>:11434 --model mistral "Tu joues aux échecs ?"
```

## 5. Tester avec les topics

Terminal 1 : `ros2 launch chessmate_llm llm.launch.py`

Terminal 2 : écouter les réponses
```bash
ros2 topic echo /chessmate/llm/reply
```
Terminal 3 : écouter les gestes
```bash
ros2 topic echo /chessmate/llm/actions
```
Terminal 4 : simuler l'ASR (texte brut, ou le même JSON que `chessmate_voice`)
```bash
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String "{data: 'Bonjour Chessmate, on fait une partie ?'}"
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String '{data: "{\"text\": \"Tu connais le roque ?\", \"final\": true}"}'
```
Simuler une phrase coupée en deux (une seule réponse attendue, après le 2e message) :
```bash
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String '{data: "{\"text\": \"Explique-moi comment\", \"final\": false}"}'
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String '{data: "{\"text\": \"on fait le roque\", \"final\": true}"}'
```
Donner du contexte de partie (optionnel, sera ajouté au prompt système) :
```bash
ros2 topic pub --once /chessmate/llm/context std_msgs/msg/String "{data: 'Tu joues les blancs. Le joueur vient de jouer e5.'}"
```
Effacer la mémoire de conversation (nouvelle partie / nouveau joueur) :
```bash
ros2 service call /chessmate_llm/reset_history std_srvs/srv/Trigger
```

Puis le test réel : `ros2 launch chessmate_llm chat.launch.py` et parler au robot.

## 6. Personnaliser

Tout est dans `config/llm_params.yaml` (équivalent du `custom_settings.toml` de Booster) :

| Paramètre | Rôle |
|---|---|
| `system_prompt` | personnalité de Chessmate et liste des gestes autorisés |
| `model`, `think` | modèle Ollama ; `think: "false"` pour les modèles à raisonnement |
| `num_predict` | longueur max des réponses (garder court pour la future TTS) |
| `max_history_turns`, `history_timeout_s` | mémoire de la conversation ; oubliée après 5 min de silence |
| `keep_alive`, `warmup` | garde le modèle chargé sur le GPU, préchargé au démarrage du noeud |
| `error_reply` | phrase publiée si l'Alienware ne répond pas (vide = rien) |
| `ollama_host` | adresse d'Ollama sur l'Alienware ; obligatoire, surchargeable par `ollama_host:=` |
| `partial_timeout_s` | attente max de la suite d'un énoncé coupé à 8 s |

**Balises d'action** : si le modèle écrit `Bien joué ! 【[{"cmd":"nod"}]】`, le texte publié est `Bien joué !` et `/chessmate/llm/actions` reçoit `[{"cmd": "nod"}]`. Aucun noeud n'exécute encore ces gestes : un futur noeud pourra s'abonner à ce topic et appeler le SDK Booster.

## 7. Dépannage

| Symptôme | Cause probable |
|---|---|
| `Paramètre 'ollama_host' vide` au démarrage | IP de l'Alienware pas encore mise dans le YAML |
| `Ollama injoignable ... Connection refused` | `OLLAMA_HOST` pas pris en compte (Ollama pas redémarré) |
| `... timed out` | pare-feu Windows, mauvaise IP, ou profil réseau « Public » |
| `HTTP 404 ... model not found` | modèle non téléchargé : `ollama pull <modele>` sur l'Alienware |
| 1re réponse très lente | chargement du modèle ; normal, `warmup` et `keep_alive` l'évitent ensuite |
| Réponses lentes en continu | modèle sur CPU (`ollama ps`) : prendre un modèle plus petit |
| Réponses en anglais / trop longues | renforcer `system_prompt`, baisser `num_predict` |

Tests unitaires : `colcon test --packages-select chessmate_llm && colcon test-result --verbose`
