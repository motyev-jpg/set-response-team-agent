# Deploy from Windows PowerShell

These are the same steps as "Deploy to the Claude Platform" in the README, written for PowerShell. Run them one block at a time, in one PowerShell window, from the repo folder:

```powershell
cd $HOME\Documents\set-response-team-agent
```

```powershell
git checkout main
```

```powershell
git pull
```

## 0. Install and sign in to `ant`

1. **Download.** Get the Windows build (`windows_amd64`) of the Anthropic CLI from https://github.com/anthropics/anthropic-cli/releases.
2. **Install.** Unzip it and put `ant.exe` in a folder on your PATH, or in the repo folder and call it as `.\ant.exe` in every step below.
3. **If there's no Windows build:** use WSL and the bash steps in the README instead.

Check that it runs:

```powershell
ant --version
```

Sign in:

```powershell
ant auth login
```

Confirm which organization and workspace you are signed in to:

```powershell
ant auth status
```

If `ANTHROPIC_API_KEY` is set in this window (from the eval), it takes priority over `ant auth login`. Either is fine, but `ant auth status` must show the account you expect.

## 1. Create the agent, environment and vault

**Dry run.** This changes nothing. It must list 3 resources to create: the agent (with its skill), the environment and the vault.

```powershell
ant apply --dry-run -v agents/set-response-team/agent.md agents/set-response-team/environment.yaml agents/set-response-team/vault.yaml
```

**Create them:**

```powershell
ant apply --yes agents/set-response-team/agent.md agents/set-response-team/environment.yaml agents/set-response-team/vault.yaml
```

This writes `claude-lock.json` in the repo folder. Read the vault ID from it:

```powershell
$lock = Get-Content claude-lock.json -Raw | ConvertFrom-Json
```

```powershell
$VAULT_ID = $lock.resources.'./agents/set-response-team/vault.yaml'.id
```

```powershell
$VAULT_ID
```

The last command should print an ID that starts with `vlt_`.

## 2. Add the Airtable token to the vault

### Option A: Claude Console (easiest)

In platform.claude.com, open **Vaults → set-response-team → Add credential**:
- **Type:** Environment variable
- **Name:** `AIRTABLE_TOKEN`
- **Value:** your Airtable token
- **Allowed host:** `api.airtable.com`
- **Inject into:** header (the default)

### Option B: PowerShell

**Type the token at a hidden prompt.** It is not shown on screen and is not saved in history:

```powershell
$secure = Read-Host "Airtable token" -AsSecureString
```

```powershell
$CMA_AIRTABLE_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
```

**Check the token before saving it.** This should print `RequestID` and a number:

```powershell
(Invoke-RestMethod -Uri "https://api.airtable.com/v0/appTHdjRAiYMLB4Ik/tbluaxlKEujVf0cYo?maxRecords=1&fields%5B%5D=RequestID" -Headers @{ Authorization = "Bearer $CMA_AIRTABLE_TOKEN" }).records[0].fields
```

**Save it in the vault.** The token is sent to `api.airtable.com` only, in the Authorization header:

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
@{
  display_name = "Airtable (Service Requests)"
  auth = @{
    type = "environment_variable"
    secret_name = "AIRTABLE_TOKEN"
    secret_value = $CMA_AIRTABLE_TOKEN
    networking = @{ type = "limited"; allowed_hosts = @("api.airtable.com") }
    injection_location = @{ header = $true; body = $false }
  }
} | ConvertTo-Json -Depth 5 -Compress | ant beta:vaults:credentials create --vault-id $VAULT_ID
```

**Clear the token from this window:**

```powershell
Remove-Variable CMA_AIRTABLE_TOKEN, secure
```

### Check (either option)

The output should show one credential named `AIRTABLE_TOKEN`. Secrets are never shown.

```powershell
ant beta:vaults:credentials list --vault-id $VAULT_ID
```

## 3. Create the hourly deployment, paused

**Write the vault ID into the deployment file,** replacing `YOUR_VAULT_ID`:

```powershell
$f = "agents/set-response-team/deployment-hourly.yaml"
```

```powershell
[IO.File]::WriteAllText((Resolve-Path $f), ((Get-Content $f -Raw) -replace 'YOUR_VAULT_ID', $VAULT_ID), [Text.UTF8Encoding]::new($false))
```

```powershell
Select-String -Path $f -Pattern vault_ids
```

The last line must show your `vlt_...` ID.

**Dry run.** The agent and environment should show as unchanged, and the deployment as create:

```powershell
ant apply --dry-run -v agents/set-response-team/deployment-hourly.yaml
```

**Create the deployment and pause it right away.** A deployment is live from the moment it is created, so run this as one block:

```powershell
ant apply --yes agents/set-response-team/deployment-hourly.yaml
if ($LASTEXITCODE -eq 0) {
  $lock = Get-Content claude-lock.json -Raw | ConvertFrom-Json
  $DEPLOYMENT_ID = $lock.resources.'./agents/set-response-team/deployment-hourly.yaml'.id
  ant beta:deployments pause --deployment-id $DEPLOYMENT_ID
  $DEPLOYMENT_ID
}
```

## 4. Run it once by hand

A manual run works while the deployment is paused.

```powershell
ant beta:deployments run --deployment-id $DEPLOYMENT_ID
```

This shows the session ID of that run:

```powershell
ant beta:deployment-runs list --deployment-id $DEPLOYMENT_ID --max-items 1
```

Then check the result:
1. **In the Console:** open **Sessions** and select that session. The agent's last message lists each request and its team.
2. **In Airtable:** every request should now have a **Responsible Team** and a **Team Reason**.

## 5. Start the hourly schedule

When the manual run looks right:

```powershell
ant beta:deployments unpause --deployment-id $DEPLOYMENT_ID
```

It now runs Sunday to Friday, every hour from 07:00 to 19:00 Israel time, sometimes up to about 9 minutes late.

## 6. Save the IDs in git

`claude-lock.json` and the deployment file now hold the resource IDs. They are not secrets. Switch to `dev` (your uncommitted changes come with you), then commit and push them there. Write "please merge" afterwards to bring them to `main`.

```powershell
git checkout dev
```

```powershell
git pull
```

```powershell
git add claude-lock.json agents/set-response-team/deployment-hourly.yaml
```

```powershell
git commit -m "Record deployed resource IDs"
```

```powershell
git push
```

## Later

The `$DEPLOYMENT_ID` variable is gone in a new PowerShell window. Read it again first:

```powershell
$DEPLOYMENT_ID = (Get-Content claude-lock.json -Raw | ConvertFrom-Json).resources.'./agents/set-response-team/deployment-hourly.yaml'.id
```

Then use the command you need:

- **Stop the scheduled runs:**

  ```powershell
  ant beta:deployments pause --deployment-id $DEPLOYMENT_ID
  ```

- **Find failed runs:**

  ```powershell
  ant beta:deployment-runs list --deployment-id $DEPLOYMENT_ID --has-error
  ```

- **Apply a change to `agent.md`:** apply the agent, then apply the deployment so it moves to the new agent version.

  ```powershell
  ant apply --yes agents/set-response-team/agent.md
  ```

  ```powershell
  ant apply --yes agents/set-response-team/deployment-hourly.yaml
  ```
