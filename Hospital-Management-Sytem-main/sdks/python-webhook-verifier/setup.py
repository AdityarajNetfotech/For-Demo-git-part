from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="meridian-webhook-verifier",
    version="1.0.0",
    author="Meridian HMS",
    author_email="developers@meridian.health",
    description="HMAC verification SDK for Meridian HMS outbound FHIR webhooks",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/meridian-hms/webhook-verifier-python",
    packages=find_packages(),
    classifiers=[
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "License :: OSI Approved :: MIT License",
        "Topic :: Software Development :: Libraries",
        "Topic :: Security :: Cryptography",
        "Framework :: Flask",
        "Framework :: FastAPI",
    ],
    python_requires=">=3.8",
    install_requires=[],
    extras_require={
        "flask": ["Flask>=2.0"],
        "fastapi": ["fastapi>=0.95", "starlette>=0.27"],
        "dev": ["pytest>=7.0", "pytest-asyncio>=0.21"],
    },
    keywords="meridian hms webhook hmac fhir healthcare verification",
)
