#!/usr/bin/env python3
"""
setup.py for cli-anything-teams

Install with: pip install -e .
"""

import os

from setuptools import setup, find_namespace_packages

_README = "cli_anything/teams/README.md"

setup(
    name="cli-anything-teams",
    version="0.1.0",
    author="cli-anything contributors",
    author_email="",
    description=(
        "CLI harness for Microsoft Teams meeting transcripts - import .vtt/.docx "
        "transcripts downloaded from Teams and normalize them for agents drafting meeting minutes"
    ),
    long_description=open(_README, "r", encoding="utf-8").read()
    if os.path.exists(_README)
    else "CLI harness for Microsoft Teams meeting transcripts.",
    long_description_content_type="text/markdown",
    url="https://github.com/HKUDS/CLI-Anything",
    packages=find_namespace_packages(include=["cli_anything.*"]),
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "Topic :: Communications :: Conferencing",
        "Topic :: Text Processing",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
    ],
    python_requires=">=3.10",
    install_requires=[
        "click>=8.0.0",
        "prompt-toolkit>=3.0.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0.0",
        ],
        # Stage 2 (Teams web session). Uses the installed Google Chrome
        # (channel="chrome"); no 'playwright install' needed.
        "browser": [
            "playwright>=1.45",
        ],
    },
    entry_points={
        "console_scripts": [
            "cli-anything-teams=cli_anything.teams.teams_cli:main",
            # alias requested for SEA use; same program, same data folder
            "sea-teams=cli_anything.teams.teams_cli:main",
        ],
    },
    package_data={
        "cli_anything.teams": ["skills/*.md", "tests/fixtures/*.vtt", "tests/fixtures/*.docx"],
    },
    include_package_data=True,
    zip_safe=False,
)
