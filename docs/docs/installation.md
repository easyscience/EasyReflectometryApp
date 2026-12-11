# Installation

To make the installation of EasyReflectometry as easy as possible, we prepare packaged releases for three major operating systems:

- [Windows](https://github.com/EasyScience/EasyReflectometryApp/releases/download/v1.8.0/EasyReflectometryApp_v1.8.0_windows-2022.zip)
- [MacOS (Silicon)](https://github.com/EasyScience/EasyReflectometryApp/releases/download/v1.8.0/EasyReflectometryApp_v1.8.0_macos-15-AppleSilicon.zip)
- [Linux (built on Ubuntu-22.04)](https://github.com/EasyScience/EasyReflectometryApp/releases/download/v1.8.0/EasyReflectometryApp_v1.8.0_ubuntu-22.04.zip)
- [Linux (built on Ubuntu-24.04)](https://github.com/EasyScience/EasyReflectometryApp/releases/download/v1.8.0/EasyReflectometryApp_v1.8.0_ubuntu-24.04.zip)

## Upgrading from an earlier version

Installers newer than version 1.5.0 can install over an earlier version. When the chosen folder already holds one, the _Installation Folder_ page says so and offers two links:

- _Remove the earlier version_ replaces the earlier version with the new one in the same folder.
- _install into a separate folder_ keeps the earlier version; the new one is installed into a separate folder named after its version, such as `EasyReflectometryApp-1.8.0`.

(Installers of versions 1.6.0 to 1.8.0 ask the same question in a message box, with _Yes_ and _No_.)

Close EasyReflectometry before upgrading: an earlier version that is still running cannot be removed.

Installers of version 1.5.0 and older stop with the message _"The directory you selected already exists and contains an installation"_. With those, remove the earlier version first: run **MaintenanceTool** from its installation folder, select _Remove all components_ and follow the instructions. Alternatively, choose a different installation folder.

If the relevant EasyReflectometry installation does not work on your system, then please try installation from source.

## Installation from source

1. Clone EasyReflectometryApp repo from GitHub

    ```bash
    git clone https://github.com/easyScience/EasyReflectometryApp
    ```

2. Go to EasyReflectometryApp directory
3. Create miniforge conda environment with the name era_312 for EasyReflectometryApp

    ```bash
    conda create --name era_312 python=3.12
    ```

4. Create environment for EasyReflectometryApp and install it and its dependences using pip

    ```bash
    pip install -e .
    ```

5. Launch EasyReflectometry application in the created environment

    ```bash
    python src/easyreflectometry_app/main.py
    ```

