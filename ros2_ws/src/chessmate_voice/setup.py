from glob import glob

from setuptools import setup

package_name = "chessmate_voice"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/launch", glob("launch/*.py")),
        (f"share/{package_name}/config", glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="PING CHESSMATE",
    description="French voice recognition for CHESSMATE (Booster T1)",
    license="MIT",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "asr_node = chessmate_voice.asr_node:main",
            "intent_node = chessmate_voice.intent_node:main",
        ],
    },
)
