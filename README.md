# Codex Privacy Audit

Check your Mac for a reported ChatGPT Desktop build and see what sensitive text could appear in a Git diff. The checker prints counts and status. The report omits file paths, matched values and source lines. It makes no upload requests, installs nothing and leaves your settings alone.

**A match cannot show that a file was uploaded.** An empty result cannot rule out past collection. Ignore unsolicited commands or downloads in issue replies. Do not post your raw report, configuration, logs, diffs or checkpoints in an issue.

## Before installing ChatGPT

1. Start with [OpenAI's official download page](https://chatgpt.com/download/). You do not need a third-party installer, security skill or browser extension. If you only want to chat, you can use [ChatGPT on the web](https://chatgpt.com/) without giving a desktop coding agent a project folder.
2. Keep sensitive projects out of Desktop while the [reported Git diff issue](https://github.com/openai/codex/issues/71902) is unresolved for your version. The report concerns Desktop coding sessions with a Git workspace. It does not show that merely installing ChatGPT sends all files on a device.
3. For a first coding test, use a new folder containing only sample files. Check older projects for uncommitted and untracked material before opening them. Turning off analytics alone may not prevent the reported behavior.

The default check below works on macOS even before installation. An absent app cannot tell you whether a future download contains a fix. This tool does not inspect Windows or phone installations.

**What the evidence shows.** A [Linux Desktop test on 26.1218.102019](https://github.com/openai/codex/issues/71902) found synthetic credentials from tracked and untracked files in outgoing analytics requests with training and analytics off. This is evidence of a disclosure risk in that test. It does not establish that your credentials were sent. [OpenAI says Lockdown Mode](https://help.openai.com/en/articles/20001061-lockdown-mode) leaves Codex network access unchanged.

[Other claims](https://x.com/ns123abc/status/2138694575711527142) draw on a [separate local audit](https://nehumorist.github.io/codex-local-audit/). Its serial-number check was inactive on the test machine. Local snapshots and app history alone cannot establish an upload. Avoid third-party “verify your machine” downloads.

## Check your Mac

Use Python 3.11 or newer on macOS. Review [the script](codex_privacy_check.py) first. Run these commands from the downloaded folder. No administrator access or Python packages are needed.

```sh
python3 -I -B codex_privacy_check.py
```

This checks standard app locations, process names and parent process IDs, the analytics preference in the default Codex user config, and the number of entries in the default turn-diff checkpoint directory. It does not open checkpoint contents or scan projects by default.

- **matches_reported_build** compares version 26.1218.102019 and macOS build 49173. A different version is unclassified. Missing app entries mean no matching installation was found in the two standard Applications folders.
- **desktop_main_running** checks for known main executables. Bundled helpers may run separately. Both process fields say unknown if process inspection fails.
- **codex_processes_parented_by_t3** counts direct children matching a process-name heuristic. It cannot verify your login, the effective configuration or network behavior.
- **user_analytics** reports the stored boolean. Unset means the client default applies. Overrides, managed settings and alternate homes can differ. If alternate_home_in_shell is true, the report still describes the default home.
- **checkpoint_directory** describes local state only. An absent directory cannot rule out older activity.

## Check Git metadata without scanning project files

Even a clean checkout can reveal a project name through a remote URL or branch. From this folder, replace the dot with a trusted local worktree root. The same Git requirements and trust limits as the content scan below apply.

```sh
python3 -I -B codex_privacy_check.py --git-state .
```

This separate mode reports whether HEAD is symbolic (usually a branch), whether it resolves to a commit, and the number of distinct remote names with a URL key in the local repository config. For remotes, it asks Git for key names only. It prints no names, URLs or commit hashes. Inherited settings, worktree-specific config, includes and URL rewrites are outside this count. A remote can have multiple URLs. A new repository can have a branch name before its first commit. Repeat `--git-state` for more roots. Use `--repo` separately for files. Exit 0 means the metadata queries completed, even if remotes exist. Exit 2 means at least one root could not be checked.

**Why this matters.** A [public report](https://x.com/HarshithLucky3/status/2138670544530845943) described a second event. In a static check of the macOS 26.1218.102019 app, we found `codex_turn_git_state_event` and fields for the branch, HEAD commit ID and remote fetch URLs. The code inspected selects up to 32 remote names and removes URL usernames, passwords, query strings and fragments. Hostnames and paths can still identify an organization or project. A commit ID is different from the contents of a commit. Neither this code inspection nor local checkpoints establish that a given account transmitted the event.

## Check a specific Git project

Use a trusted, fully local worktree that you have permission to inspect. macOS may prompt you to install Command Line Tools if Git is missing. Symlinked project roots return incomplete coverage. Git must be available at `/usr/bin/git`. Do not use this on unknown repository downloads, network mounts or cloud placeholders. Git can consult local configuration, ignore rules and linked worktree metadata. This script is not a sandbox.

```sh
python3 -I -B codex_privacy_check.py --repo .
```

Replace the dot with the path to the project root. Repeat `--repo` for additional roots. Results are numbered in argument order. Add `--system` to include the Mac check. The scanner reads tracked files, including unchanged ones, and untracked files visible to Git. It compares staged and working copies and examines prior tracked text on staged changes, including deletions. No clean filters are intentionally run. Raw byte comparisons can count line-ending changes.

### Read the counts

Start with **selected_content_complete**. False means at least one check was limited. Next look at each project's **pending_review_paths**. Missing counters mean zero only for the parts successfully checked.

For example, a synthetic result with one pending review path and one pending secret filename means one changed or untracked path looks like a credential file. Review it privately in your editor. A category can match the same file as another category.

| Prefix or field | Meaning |
| --- | --- |
| pending_ | Staged, changed, deleted or untracked paths. A match may come from an earlier version of the file. |
| tracked_ | Files matching the index without a detected staged change. |
| unclassified_ | Files whose working copy could not be classified. |
| credential_shape, literal_assignment | Patterns resembling keys, authorization headers or credential assignments. Examples and test data can match. |
| secret_filename, document_or_export_name | Broad filename hints. A filename alone says little about the contents. |
| incomplete | That root could not be checked. Check permissions and that you supplied a worktree root. |

The scanner limits reads to 8 MiB per file and 192 MiB per project for content checks. It skips content matching for common media, archives, binary content, links and submodules. Some changed media or archives may be read for byte comparison. Other gaps include ignored untracked files, full history, stashes, changes during scanning, arbitrary secrets, personal names and custom encodings. Git metadata and subprocess output can use additional memory. The checker cannot replicate Desktop's exact selection of files.

For a Git report, exit 0 means no findings or flagged gaps in scope, 1 means candidates and 2 means incomplete coverage even if candidates were also found. A system-only run returns 0 when the report is produced. Read the individual fields for missing or unreadable sources. An unexpected runtime failure exits 3 and an interruption during a scan exits 130. Discard partial output. Exit 0 cannot guarantee the absence of secrets.

## Optional analytics opt-out

[OpenAI documents the analytics switch](https://learn.chatgpt.com/docs/config-file/config-reference). For a reversible change, record the original value privately. Edit your active Codex user config, normally `~/.codex/config.toml`. If an analytics table exists, edit its enabled key in place. Otherwise add the following only if the key is not already defined in another TOML form.

```toml
[analytics]
enabled = false
```

Start a fresh client after saving work. Rerun the Mac check to confirm the default user file. To undo, restore the earlier value or remove just what you added. Explicit telemetry exporters, normal model requests and account training preferences are separate.

**Do not rely on this switch to prevent the reported Desktop behavior.** A [researcher's report](https://mooth.ai/blog/chatgpt-desktop-privacy-switch-bypass) and [independent Desktop reproduction](https://github.com/openai/codex/issues/71902) describe Git changes included in analytics events. The latter reports uploads with native analytics disabled. Keep sensitive projects out of Desktop until you can verify a fix. Keep sensitive exports outside worktrees. [Git ignore rules](https://git-scm.com/docs/gitignore) do not protect already tracked files.

## T3 Code

[T3 Code v0.1.18](https://github.com/pingdotgg/t3code/blob/v0.1.18/apps/server/src/provider/codexLaunchArgs.ts) launches a separate Codex app-server. In a macOS check with Codex 0.180.0, a live T3 session continued to run tools, and a fresh standalone app-server authenticated and answered two test turns with analytics disabled. This checks functionality only. Neither this scanner nor that test captured T3 traffic. Avoid blocking shared ChatGPT hosts if you depend on sign-in and model access.

### T3 usage reporting is a separate setting

In [T3 Code 0.1.18](https://github.com/pingdotgg/t3code/blob/v0.1.18/docs/user/telemetry.md), open Settings → General → Privacy & telemetry. Minimal is the default. It includes model and tool names, timing, token counts and hashed identifiers. Off stops usage reporting, automatic error reports, connection diagnostics and agent feedback delivery. It discards queued events and can sync to connected hosts. Provider requests, updates and local logs continue. This script does not change T3.

## Before running an unfamiliar project

Read agent instructions, hooks and automation settings before trusting a repository. Check the actual publisher and pinned source of any skill. [JFrog documented lookalike skills](https://research.jfrog.com/post/leaderboardcoup-skills-sh-campaign-windows-infostealer/) and [AIR documented malicious project settings](https://www.air.security/blog-posts/ai-hulud). Never paste a purported fix from an issue reply into a terminal or agent.

If you run a Vite development server, keep it on loopback and check its installed version against the [Vite advisory](https://github.com/vitejs/vite/security/advisories/GHSA-p4f5-76q4-ffq7) before allowing network access. These supply-chain and server checks are separate from the Git text scan.

## Tests and related work

Run `python3 -I -B test_privacy_check.py` for synthetic Git tests. For Claude Desktop and browser cache checks, see [Claude Cache Audit](https://github.com/alberthuangtv13/claude-cache-audit).
