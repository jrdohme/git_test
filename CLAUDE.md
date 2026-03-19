# CLAUDE.md

This file provides guidance for AI assistants working with this repository.

## Repository Overview

A simple introductory Git repository created by Jack to learn Git fundamentals.

## Repository Structure

```
git_test/
├── README.md          # Project description
├── hello_world.txt    # Empty placeholder file
└── CLAUDE.md          # This file
```

## Branches

- `master` — main branch
- `claude/*` — branches used by Claude Code for AI-assisted tasks

## Development Conventions

- This is a learning/test repository with no build system, tests, or CI.
- Commits should have short, descriptive messages (e.g. `Add hello_world.txt`).
- Keep changes small and focused given the repo's educational purpose.

## Git Workflow

```bash
# Standard workflow
git checkout -b <branch-name>
git add <files>
git commit -m "Description of change"
git push -u origin <branch-name>
```

Claude Code branches must follow the pattern `claude/<description>-<sessionId>`.
