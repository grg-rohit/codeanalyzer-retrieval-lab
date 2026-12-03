# Research application dependency setup

The self-contained release includes the .NET application, but Ollama and Graphify
are external dependencies. The research app checks them on every launch and again
before indexing. Missing dependencies open the setup section in the left sidebar.
The section can also be opened through **Dependency setup** at any time.

- **Install Ollama** opens the official download page. Complete the installer and
  start Ollama; the check verifies its local API at localhost:11434.
- **Install Graphify** runs `uv tool install graphifyy` when uv is available.
  If uv is missing, **uv installation** opens its official installation instructions.
- **Recheck dependencies** verifies the current state after installation or repair.

On Windows, command resolution includes the current user/machine PATH and common
user installation locations, allowing newly installed tools to be found without
restarting the research app. This resolver is also used for actual Graphify calls.

Indexing does not proceed until both dependencies are ready. Installing these tools
does not install answer or embedding models; configure those separately in the model
section. Installers are never run automatically on application launch.

For release QA on a clean Windows machine, launch the extracted release without
Ollama/Graphify, confirm setup appears, install dependencies through its actions,
recheck readiness, and index a repository. Close the app, remove a dependency, and
relaunch to verify setup appears again. Also test an installed but stopped Ollama.
