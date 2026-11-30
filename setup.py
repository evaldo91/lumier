from setuptools import setup, find_packages

setup(
    name="lumier",
    version="0.1.0",
    description="Tradutor ao vivo EN → PT-BR (Faster-Whisper + Ollama + Piper/espeak)",
    author="Evaldo (ButzkeTech)",
    python_requires=">=3.10",
    packages=find_packages(),
    install_requires=[
        "faster-whisper",
        "numpy",
        "requests",
        "rich",
        "python-dotenv",
        "piper-tts",
    ],
    entry_points={
        "console_scripts": [
            "lumier = lumier.main:main",
        ],
    },
    include_package_data=True,
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: POSIX :: Linux",
    ],
)
