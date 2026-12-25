# Security

**Found a problem?** Please do not open a public issue. Use [Report a vulnerability](https://github.com/Atharv-design/Arvox/security/advisories/new) on GitHub, or write to [atharvgupta790@gmail.com](mailto:atharvgupta790@gmail.com) with "Arvox security" in the subject. Tell me your Arvox version, what happens, and the steps to see it. Never send your AI keys.

I am one developer, so I cannot promise a fixed time, but I put security first. If you like, I will thank you by name once it is fixed.

**Supported version:** the newest one. Arvox tells you when an update is out.

**Get Arvox only from** https://github.com/Atharv-design/Arvox. A copy from anywhere else may have been changed.

## How updates are protected

- Every update.json is **signed** with a private key that never leaves the developer's PC. Arvox checks the signature with the public key built into it, and then checks the installer's SHA-256. An update that is not signed, or was changed in any way, is refused, even if someone took over this GitHub repository.
- A check on every push fails if update.json is not signed.
- CodeQL scans the code every week and on every change, and Dependabot watches the libraries and the GitHub Actions.
- Arvox never runs code from a web page, and never sends your files, keys or voice anywhere except to the AI provider you chose.
