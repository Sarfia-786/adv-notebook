# Contributing to Adv Notebook

**📍 This file has moved!**

All contribution guidelines have been consolidated into the new development documentation structure.

👉 **[Read the Contributing Guide](docs/7-DEVELOPMENT/contributing.md)**

---

## Quick Links

- **Want to contribute code?** → [Contributing Guide](docs/7-DEVELOPMENT/contributing.md)
- **Want to understand the architecture?** → [Architecture Overview](docs/7-DEVELOPMENT/architecture.md)
- **Want to understand what we're building?** → [Vision & Principles](VISION.md)
- **Want to understand our engineering practices?** → [Design Principles](docs/7-DEVELOPMENT/design-principles.md)
- **Are you a maintainer?** → [Maintainer Guide](docs/7-DEVELOPMENT/maintainer-guide.md)
- **Setting up locally?** → [Development Setup](docs/7-DEVELOPMENT/development-setup.md)

---

## The Contribution Workflow

**TL;DR**: Feature requests, product/design/architecture proposals, and other non-trivial ideas
start in [GitHub Discussions](https://github.com/Sarfia-786/adv-notebook/discussions/new?category=ideas).
Reproducible bugs start in Issues. Coding starts from an approved and assigned Issue. Small obvious
fixes (typos, docs, tiny bugs) can still go straight to a PR.

This prevents wasted effort and ensures your work aligns with the project. [See details →](docs/7-DEVELOPMENT/contributing.md)

---

For all contribution details, see **[docs/7-DEVELOPMENT/contributing.md](docs/7-DEVELOPMENT/contributing.md)**.

## Verification Gate & Security Standards

- **Verification Specification**: Review [docs/engineering/verification.md](docs/engineering/verification.md) for the 4-layer production verification standard and required checks (`Adv Notebook Verification Gate`).
- **PR Template & Evidence**: Complete all sections of [.github/pull_request_template.md](.github/pull_request_template.md), including tracker linkage (`Part of #4` or `Part of #5`) and verification evidence.
- **Automated Evidence Check**: Every pull request is validated by [scripts/ci/verify-pr-evidence.mjs](scripts/ci/verify-pr-evidence.mjs) to confirm required evidence and fail-closed security compliance before merge.
