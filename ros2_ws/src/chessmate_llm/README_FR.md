# chessmate_llm : conversation en français avec un LLM local (Ollama)

Chaîne complète :

```
micro -> chessmate_voice (Whisper fr) --/chessmate/asr/text--> chessmate_llm --HTTP LAN--> Ollama (Alienware, GPU)
                                                                     |
                                     /chessmate/llm/reply  <---------+  (texte)
```

Aucun service payant, aucune dépendance pip : le noeud parle à Ollama en HTTP avec la bibliothèque standard Python.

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
curl http://192.168.10.XX:11434/api/tags        # remplacer par l'IP de l'Alienware
```
Une liste JSON des modèles doit s'afficher.

## 3. Installer le package dans le workspace

Copier le dossier `chessmate_llm/` dans `ros2_ws/src/` (à côté de `chessmate_voice`), sur la branche `feature/llm-chat` :

```
ros2_ws/
  src/
    chessmate_voice/
    chessmate_llm/        <- ce dossier
changelog/
  2026-12-03_chessmate_llm.md   <- fichier CHANGELOG_ENTRY.md fourni, à renommer selon votre convention
```

Puis :
```bash
cd ~/ros2_ws
source /opt/ros/humble/setup.bash
colcon build --packages-select chessmate_llm
source install/setup.bash
```

**Avant de lancer** : indiquer l'adresse de l'Alienware. Aucune IP n'est écrite dans le code. Au choix :
- variable d'environnement (recommandé, rien à rebuild) : `export CHESSMATE_OLLAMA_HOST=http://192.168.10.XX:11434` (à mettre dans `~/.bashrc` du robot) ;
- ou `ollama_host` dans `config/llm_params.yaml` (prioritaire sur la variable), puis reconstruire.

Sans l'un ni l'autre, le noeud utilise `http://localhost:11434` (pratique pour tester sur un PC où Ollama tourne).

## 4. Lancer

```bash
ros2 launch chessmate_llm llm.launch.py
# ou avec un autre fichier de paramètres :
ros2 launch chessmate_llm llm.launch.py params_file:=/chemin/vers/mes_params.yaml
# ou sans launch, en surchargeant un paramètre :
ros2 run chessmate_llm llm_node --ros-args --params-file src/chessmate_llm/config/llm_params.yaml -p ollama_host:=http://192.168.10.42:11434
```

Test express de la liaison sans ROS :
```bash
ros2 run chessmate_llm ollama_cli --host http://192.168.10.XX:11434 --model mistral "Tu joues aux échecs ?"
```

## 5. Tester avec les topics

Terminal 1 : `ros2 launch chessmate_llm llm.launch.py`

Terminal 2 : écouter les réponses
```bash
ros2 topic echo /chessmate/llm/reply
```
Terminal 3 : simuler l'ASR
```bash
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String "{data: 'Bonjour Chessmate, on fait une partie ?'}"
# ou au format JSON de chessmate_voice :
ros2 topic pub --once /chessmate/asr/text std_msgs/msg/String '{data: "{\"text\": \"On joue ?\", \"confidence\": 0.9}"}'
```
Donner du contexte de partie (optionnel, sera ajouté au début du dernier message envoyé au LLM) :
```bash
ros2 topic pub --once /chessmate/llm/context std_msgs/msg/String "{data: 'Tu joues les blancs. Le joueur vient de jouer e5.'}"
```
Effacer la mémoire de conversation (nouvelle partie / nouveau joueur) :
```bash
ros2 service call /chessmate_llm/reset_history std_srvs/srv/Trigger
```

Puis le test réel : lancer `chessmate_voice` + `chessmate_llm` et parler au robot.

## 6. Personnaliser

Tout est dans `config/llm_params.yaml` (équivalent du `custom_settings.toml` de Booster) :

| Paramètre | Rôle |
|---|---|
| `system_prompt` | personnalité de Chessmate |
| `model`, `think` | modèle Ollama ; `think: "false"` pour les modèles à raisonnement |
| `num_predict` | longueur max des réponses (garder court pour la future TTS) |
| `max_history_turns`, `history_timeout_s` | mémoire de la conversation ; oubliée après 5 min de silence |
| `keep_alive`, `warmup` | garde le modèle chargé sur le GPU, préchargé au démarrage du noeud |
| `min_confidence` | ignore les phrases dont la confiance Whisper est trop basse (0 = désactivé) |
| `error_reply` | phrase publiée si l'Alienware ne répond pas (vide = rien) |

Le noeud LLM ne fait que parler : il ne commande aucun mouvement. Les déplacements de pièces restent gérés par la partie échecs/manipulation du robot.

## 7. Dépannage

| Symptôme | Cause probable |
|---|---|
| `Ollama injoignable ... Connection refused` | `OLLAMA_HOST` pas pris en compte (Ollama pas redémarré) |
| `... timed out` | pare-feu Windows, mauvaise IP, ou profil réseau « Public » |
| `HTTP 404 ... model not found` | modèle non téléchargé : `ollama pull <modele>` sur l'Alienware |
| 1re réponse très lente | chargement du modèle ; normal, `warmup` et `keep_alive` l'évitent ensuite |
| Réponses lentes en continu | modèle sur CPU (`ollama ps`) : prendre un modèle plus petit |
| Réponses en anglais / trop longues | renforcer `system_prompt`, baisser `num_predict` |

