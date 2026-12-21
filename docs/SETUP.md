# Profile System Setup & Architecture

This repository powers the custom GitHub Profile for **Mohammad Maaz** (`@MohdMaaz000`).

## Repository Structure

```text
.
├── .github/
│   └── workflows/
│       ├── update-shooter.yml     # Daily scheduled + manual contribution GIF update
│       └── update-stats.yml       # 12-hour scheduled + manual telemetry SVG update
├── assets/
│   ├── maaz-header.svg            # Hero banner
│   ├── neural-network.svg         # Inference graph topology
│   ├── ai-animation.svg           # Agentic RAG pipeline flow
│   ├── stack-card.svg             # 11-technology core stack card
│   ├── social-portfolio.svg       # Portfolio badge
│   ├── social-linkedin.svg        # LinkedIn badge
│   ├── social-email.svg           # Email badge
│   ├── projects-header.svg        # Featured systems header
│   ├── project-ai-hrms.svg        # AI HRMS Interview Engine card
│   ├── project-agentic-rag.svg    # Agentic RAG System card
│   ├── project-automation.svg     # Approval Workflow Automation card
│   ├── project-semantic-search.svg# Semantic Product Search card
│   ├── stats-header.svg           # Telemetry header
│   ├── stats-overview.svg         # Auto-updated account overview metrics
│   ├── stats-langs.svg            # Auto-updated language distribution
│   └── contribution-shooter.gif   # Auto-updated space-shooter contribution GIF
├── scripts/
│   ├── update_stats.py            # GitHub API / GraphQL stats -> SVG generator
│   └── generate_shooter.py        # Contribution matrix -> Pillow space-shooter GIF
├── docs/
│   └── SETUP.md
├── requirements.txt
└── README.md
```

## Local Execution

1. Install Python 3.11+ and dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. (Optional) Set `GITHUB_TOKEN` to use GitHub GraphQL and avoid unauthenticated REST rate limits:
   ```bash
   export GITHUB_TOKEN=ghp_...
   ```
3. Regenerate live statistics SVGs:
   ```bash
   python scripts/update_stats.py --user MohdMaaz000
   ```
4. Regenerate the contribution space-shooter GIF:
   ```bash
   python scripts/generate_shooter.py --user MohdMaaz000
   ```

## GitHub Actions Automation & Security

- **Minimal Permissions**: Both `.github/workflows/update-shooter.yml` and `.github/workflows/update-stats.yml` declare `permissions: contents: write` at the workflow level.
- **Token Handling**: Both workflows use the built-in `${{ secrets.GITHUB_TOKEN }}` passed via environment variables, requiring no external secrets for public profile metrics.
- **Idempotent Commits**: Workflows check `git status --porcelain` before committing so empty runs never create noisy commits.
- **Deploying to Profile**: Push this repository to `https://github.com/MohdMaaz000/MohdMaaz000` (the special profile repository), then enable **Read and write permissions** under *Settings → Actions → General → Workflow permissions* if not already enabled.
- **Customizing Portfolio URL**: Currently `social-portfolio.svg` in `README.md` links to `https://github.com/MohdMaaz000/Maaz-Portfolio`. Update that `<a href="...">` in `README.md` once a custom domain is live.
