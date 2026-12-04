import re
from pathlib import Path

import setuptools

here = Path(__file__).parent
long_description = (here / "README.md").read_text(encoding="utf-8")

# Single source of truth for the version: pysirix.__version__.
version = re.search(
    r'^__version__ = "([^"]+)"',
    (here / "pysirix" / "__init__.py").read_text(encoding="utf-8"),
    re.MULTILINE,
).group(1)

setuptools.setup(
    name="pysirix",
    version=version,
    author="Moshe Uminer",
    author_email="mosheduminer@gmail.com",
    description="The SirixDB Python SDK",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/sirixdb/sirix-python-client",
    project_urls={
        "Documentation": "https://pysirix.readthedocs.io/",
        "Source": "https://github.com/sirixdb/sirix-python-client",
        "Issues": "https://github.com/sirixdb/sirix-python-client/issues",
    },
    packages=setuptools.find_packages(exclude=("tests", "tests.*")),
    entry_points={"console_scripts": ["pysirix=pysirix.shell.sirixsh:main"]},
    install_requires=["httpx >= 0.23"],
    license="Apache-2.0",
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Intended Audience :: Developers",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "License :: OSI Approved :: Apache Software License",
        "Operating System :: OS Independent",
        "Topic :: Database",
        "Typing :: Typed",
    ],
    python_requires=">=3.9",
)
