# Sentinel Git & GitHub Collaboration Workflow

This document outlines the standard collaboration model, branching conventions, code review standards, and repository hygiene rules for all contributors to the Sentinel project.

---

## 1. Branching Strategy

Sentinel follows a lightweight, trunk-based feature branching workflow:

```mermaid
gitGraph
    commit id: "Initial Commit"
    branch feat/proc-parser
    checkout feat/proc-parser
    commit id: "feat: add proc parser"
    commit id: "test: add mock proc tests"
    checkout main
    merge feat/proc-parser id: "Merge PR #1"
    branch feat/api-ingest
    checkout feat/api-ingest
    commit id: "feat: fastapi ingest endpoint"
    checkout main
    merge feat/api-ingest id: "Merge PR #2"
```

### Branch Naming Conventions

All work must occur in dedicated feature or bugfix branches branched off `main`. Use short, descriptive branch names prefixed by category:

| Prefix | Use Case | Example |
| :--- | :--- | :--- |
| `feat/` | New functionality or module | `feat/proc-net-parser`, `feat/discord-webhook` |
| `fix/` | Bug fix or error resolution | `fix/ewma-division-by-zero`, `fix/heartbeat-drift` |
| `docs/` | Documentation additions or updates | `docs/architecture-update`, `docs/readme-quickstart` |
| `test/` | Adding or refactoring automated tests | `test/add-mock-telemetry`, `test/chaos-simulator` |
| `refactor/` | Code cleanup with no functional changes | `refactor/split-alert-engine` |

> ⚠️ **Rule:** Do not commit directly to the `main` branch. All changes must arrive via reviewed Pull Requests.

---

## 2. Commit Message Guidelines

We follow the **Conventional Commits** specification to ensure clear, searchable repository history:

```text
<type>(<scope>): <short imperative description>

[optional body explaining 'why' rather than 'what']
```

### Commit Types
* `feat`: A new user-facing or system feature.
* `fix`: A bug fix.
* `docs`: Documentation changes only.
* `style`: Code style formatting (spaces, semicolons, PEP 8).
* `refactor`: Code change that neither fixes a bug nor adds a feature.
* `test`: Adding or correcting tests.
* `chore`: Maintenance tasks, dependencies, `.gitignore` updates.

### Examples
* `feat(agent): implement /proc/net/tcp state counter`
* `fix(server): handle missing auth token with 401 response`
* `docs(readme): add quickstart and architecture links`
* `test(ewma): add unit test for latency spike detection`

---

## 3. Step-by-Step Development Flow

### Step 1: Synchronize Local `main`
Always start your work from the latest state of `main`:
```bash
git checkout main
git pull origin main
```

### Step 2: Create a Feature Branch
```bash
git checkout -b feat/your-feature-name
```

### Step 3: Implement, Test, and Commit Locally
Work on your feature, write automated unit tests, and verify locally:
```bash
# Verify code runs clean
python -m unittest discover tests/

# Stage and commit your changes
git add .
git commit -m "feat(agent): add http latency measurement"
```

### Step 4: Keep Your Branch Synchronized
If other commits landed on `main` while you were working, rebase your branch on top of `main`:
```bash
git fetch origin
git rebase origin/main
```
*(If merge conflicts occur, resolve the conflicting files, run `git add <file>`, and then `git rebase --continue`).*

### Step 5: Push Branch and Open a Pull Request (PR)
```bash
git push -u origin feat/your-feature-name
```
Navigate to the GitHub repository and open a Pull Request targeting `main`.

---

## 4. Pull Request (PR) Review Guidelines

Pull requests are the primary tool for knowledge sharing and catching regressions early.

### PR Description Template
When opening a PR, include:
1. **Summary:** 2-3 sentences explaining what this PR accomplishes.
2. **Component Affected:** `Agent`, `Server`, `Dashboard`, `Simulator`, or `Docs`.
3. **How to Test:** Exact commands to verify the change locally.
4. **Screenshots / Logs:** Relevant terminal output, test results, or dashboard screenshots (if applicable).

### Peer Review Expectations
* **Minimum Reviews:** Every PR must be reviewed and approved by **at least one teammate** before merging.
* **Review Checklist for Reviewers:**
  - [ ] Does the code adhere to the established JSON contract?
  - [ ] Are exceptions handled gracefully (e.g., agent doesn't crash on network timeout)?
  - [ ] Are there unit or integration tests verifying the logic?
  - [ ] Are there any hardcoded secrets, IP addresses, or webhook URLs?
  - [ ] Does the code run cleanly without external unlisted dependencies?

### Merging Strategy
* Use **Squash and Merge** on GitHub for feature branches to keep the `main` branch history linear and readable.
* Delete the feature branch after merging.

---

## 5. Security & Sensitive Data Policy

Maintaining clean, leak-free repositories is essential.

### Strict Rules:
1. **Never commit secrets:** Under no circumstances should Discord webhook URLs, API authentication tokens, SSH private keys, or system credentials be committed.
2. **Environment Variables:** All secrets must be loaded from local environment variables (e.g., `DISCORD_WEBHOOK_URL`, `SENTINEL_AUTH_TOKEN`) or untracked `.env` files.
3. **Inspect before staging:** Always run `git status` and `git diff --staged` before committing to inspect what is being added.

### What to do if a secret is accidentally committed:
1. **Rotate the secret immediately:**
   * Invalidate and delete the exposed Discord Webhook URL in Discord server settings.
   * Generate a new webhook URL.
2. **Never assume a rollback hides a secret:** Reverting a commit or deleting a line leaves the secret visible in Git history.
3. Notify the team on the communication channel immediately so credentials can be updated safely.
