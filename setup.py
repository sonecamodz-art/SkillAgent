from setuptools import setup

setup(
    name="skill-agent",
    version="1.0.0",
    description="A local self-improving AI that learns from exercises and builds a skill library",
    py_modules=[
        "main",
        "config",
        "ollama_client",
        "embedder",
        "skill_store",
        "scorer",
        "learner",
        "agent",
    ],
    install_requires=[
        "requests>=2.31.0",
        "sentence-transformers>=2.7.0",
        "numpy>=1.26.0",
        "sympy>=1.12",
    ],
    entry_points={
        "console_scripts": [
            "sa=main:main",
        ],
    },
    python_requires=">=3.10",
)
