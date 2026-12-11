# Setting Up Your Living Scene GitHub Profile (`owsspaceship`)

This directory contains everything needed to power a **Living Scene** GitHub profile for `@owsspaceship` using free GitHub Actions and Open-Meteo weather data (no paid subscription required).

## 1. Update Your Short GitHub Bio (Profile Sidebar)

Go to **GitHub → Settings → Public profile → Bio** and paste this short bio (under GitHub's 160-character limit):

```text
Mathematics @ UCT | Mathematical Statistics, Data Science, Quantitative Finance & ML/DL — building mathematical theory from first principles.
```

*(137 characters — fits cleanly in GitHub's profile bio box.)*

Suggested sidebar fields:
- **Location:** `Cape Town, South Africa`
- **Company / Institution:** `University of Cape Town`

---

## 2. Create Your Special Profile Repository

On GitHub, use the public profile repository `owsspaceship/owsspaceship` with the `main` branch.

Push the contents of this folder to that repository:

```bash
git init -b main
git add .
git commit -m "feat: add living scene profile readme and generator"
git remote add origin https://github.com/owsspaceship/owsspaceship.git
git push -u origin main
```

---

## 3. Enable GitHub Actions Permissions

1. Open `https://github.com/owsspaceship/owsspaceship/settings/actions`
2. Under **Workflow permissions**, select **Read and write permissions** and click **Save**.
3. Go to the **Actions** tab → **Update Living Scene Profile** → click **Run workflow** to generate your live SVGs immediately.

### Optional: Include Private Contributions in Your Garden
By default, `GITHUB_TOKEN` only counts public contributions. To include private contributions as well:
1. Create a classic Personal Access Token (`Settings → Developer settings → Personal access tokens → Tokens (classic)`) with the `read:user` and `repo` scopes.
2. Add it as a repository secret named `GH_STATS_TOKEN` in `Settings → Secrets and variables → Actions`.

---

## 4. Customizing Your Projects Table

Keep the **Featured Focus Areas & Projects** table in `README.md` linked to the corresponding public repositories as you publish or update projects.
