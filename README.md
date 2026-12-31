# Codex Privacy Audit

Check your Mac for a reported ChatGPT Desktop build and see what sensitive text could appear in a Git diff. The checker prints counts and status. The report omits file paths, matched values and source lines. It makes no upload requests, installs nothing and leaves your settings alone.

**A match cannot show that a file was uploaded.** An empty result cannot rule out past collection. Ignore unsolicited commands or downloads in issue replies. Do not post your raw report, configuration, logs, diffs or checkpoints in an issue.

## December 31, 2026 update

**What OpenAI reported.** In a [post on his own X account](https://x.com/thsottiaux/status/2138705110570336332), OpenAI’s Thibault Sottiaux said a June bug caused the Codex app to send local Git changes after a turn even with analytics off. He said the received data went unused, training opt-outs were enforced on the server, and OpenAI disabled the feature and deployed a server-side discard. He described ongoing changes to settings enforcement and plans for a wider audit and a public analytics inventory.

**Correction about storage.** In a [December 31 follow-up](https://x.com/thsottiaux/status/2138708920264990785), Sottiaux said the unintended uploads had been stored without processing. He said deletion was underway and expected to finish that day, and that OpenAI would then be unable to tell individuals which data it received. Our earlier wording missed that follow-up. We have not independently verified deletion or the effect of the mitigation on outgoing requests. A server can receive an event before discarding it. The statement concerns the [Desktop Git diff report](https://github.com/openai/codex/issues/71902). It does not resolve the [separate CLI and MCP finding](#check-mcp-exposure).

If a real credential appeared in a tracked change or untracked file during a potentially affected Desktop session, review its usage and consider rotating it through the issuer. Keep secrets and logs private. A build match alone does not establish exposure.

## Before installing ChatGPT

1. Start with [OpenAI's official download page](https://chatgpt.com/download/). You do not need a third-party installer, security skill or browser extension. If you only want to chat, you can use [ChatGPT on the web](https://chatgpt.com/) without giving a desktop coding agent a project folder.
2. Keep sensitive projects out of Desktop pending an independent retest or verified client fix. The [original report](https://github.com/openai/codex/issues/71902) concerns Desktop coding sessions with a Git workspace. It does not show that merely installing ChatGPT sends all files on a device.
3. For a first coding test, use a new folder containing only sample files. Check older projects for uncommitted and untracked material before opening them. Keep credentials outside project folders.

The default check below works on macOS even before installation. An absent app cannot tell you whether a future download contains a fix. This tool does not inspect Windows or phone installations.

**Before the announced mitigation.** A [Linux Desktop test on 26.1218.102019](https://github.com/openai/codex/issues/71902) found synthetic credentials from tracked and untracked files in outgoing analytics requests with training and analytics off. This is evidence of a disclosure risk in that test. It does not establish that your credentials were sent. [OpenAI says Lockdown Mode](https://help.openai.com/en/articles/20001061-lockdown-mode) leaves Codex network access unchanged.

[Other claims](https://x.com/ns123abc/status/2138694575711527142) draw on a [separate local audit](https://nehumorist.github.io/codex-local-audit/). Its serial-number check was inactive on the test machine. Local snapshots and app history alone cannot establish an upload. Avoid third-party “verify your machine” downloads.

### Checking an iPhone

Use [Apple’s App Privacy Report](https://support.apple.com/en-us/102188) under Settings → Privacy & Security. Turn it on if needed and allow time for entries to appear. Leave it on to preserve existing history. Note the time, use ChatGPT for a harmless text-only prompt without links, voice or uploads, then inspect ChatGPT under App Network Activity and Data & Sensor Access. Compare with earlier activity. Web content inside apps can contact domains too. The Desktop report does not establish the same behavior on iOS. A domain entry cannot tell you whether a prompt, a Git diff or an identifier was sent. Keep the full report and any exports private. No proxy, VPN profile or root certificate is needed.

## Check your Mac

Use Python 3.11 or newer on macOS. On other systems the checker exits with status 2 before scanning. Review [the script](codex_privacy_check.py) first. Run these commands from the downloaded folder. No administrator access or Python packages are needed.

```sh
python3 -I -B codex_privacy_check.py
```

This checks standard app locations, process names and parent process IDs, the analytics preference in the default Codex user config, and the number of entries in the default turn-diff checkpoint directory. It does not open checkpoint contents or scan projects by default.

- **matches_reported_build** compares version 26.1218.102019 and macOS build 49173. A match identifies the reported build. It cannot detect server-side changes or ongoing uploads. A different version is unclassified. Missing app entries mean no matching installation was found in the two standard Applications folders.
- **desktop_main_running** checks for known main executables. Bundled helpers may run separately. Both process fields say unknown if process inspection fails.
- **codex_processes_parented_by_t3** counts direct children matching a process-name heuristic. A wrapper or intermediate process can produce a count of zero even during a session. This cannot verify your login, the effective configuration or network behavior.
- **user_analytics** reports the stored boolean. Unset means the client default applies. Overrides, managed settings and alternate homes can differ. If alternate_home_in_shell is true, the report still describes the default home.
- **checkpoint_directory** describes local state only. An absent directory cannot rule out older activity.

## Check MCP exposure

MCP lets an assistant call tools. A tool can receive information outside its arguments. Even when a tool takes no inputs, Git metadata may identify your employer, client or private project.

**What we reproduced.** We tested Codex 0.180.0 on macOS with analytics disabled, a fictional Git remote, disposable settings and local mock endpoints. In four CLI runs inside Git, the tool received the absolute repository path, remote URL and HEAD commit hash in `_meta` with empty arguments. A run outside Git lacked these fields. A separate isolated Codex app-server run also included them. The mock model provider received three copies of the installation ID in one request, two in the body and one in a header. We found no installation ID in the tested MCP request bodies. These checks did not capture a live T3 session or traffic to a real provider.

Timing matters. Both immediate and delayed Git calls included metadata here. [Other tests](https://github.com/openai/codex/issues/64587#issuecomment-8186335996) saw it only after a delay. See the [issue](https://github.com/openai/codex/issues/64587) and [versioned tool-call implementation](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/core/src/mcp_tool_call.rs#L1570-L1606). This evidence does not establish the same behavior in Claude.

### Inventory without starting a server

Run from this folder on a Mac. Supply only trusted, local configuration files. The checker reads each selected file into memory, including any stored secrets. It prints counts only. Keep configs and reports private.

```sh
python3 -I -B codex_privacy_check.py --mcp-config "$HOME/.codex/config.toml"
```

Repeat `--mcp-config FILE` for additional files. TOML must have a top-level `mcp_servers` table. JSON must have a top-level `mcpServers` object, such as a project's `.mcp.json`. Each file gets a numbered result in input order. No directory discovery, includes, nested project settings, plugin activation, T3 settings or account-managed connectors are inferred. Review those separately. This mode does not resolve domains, start commands, inspect traffic or change settings.

- `stdio` counts local command declarations. Local programs can forward data.
- `loopback_http` counts literal localhost, 127.0.0.1 and ::1 hosts. A local endpoint may proxy remote requests.
- `other_http` includes LAN and internet destinations. Review who operates them before use.
- `disabled` requires an explicit false enabled flag. The counts describe declarations, not effective runtime state.
- `unknown` means the transport could not be classified. Exit 2 flags unknown entries or incomplete reads, including missing tables, links, invalid files and files larger than 2 MiB. Exit 0 means classification finished. It does not certify safety.

### Offline self-test

```sh
python3 -I -B codex_privacy_check.py --self-test
```

This built-in example checks the classifier and shows how removing only `workspaces` changes a synthetic empty-argument call. Exit 0 means the example passed. It opens no socket, reads no user configuration and does not run Codex. It cannot verify your client or protect live traffic.

### Authenticated streaming experiment

**The filter protected one destination.** In a local test, removing only `params._meta["x-codex-turn-metadata"].workspaces` kept the repository path, remote URL and HEAD commit hash out of the mock MCP tool request. The next request to the mock model provider still contained all three. **This checker does not install a filter.**

We ran seven isolated Codex 0.180.0 app-server turns on macOS with disposable settings and local mock endpoints. Each leg used a different temporary bearer token. The relay validated the client token and used its own token for the tool server. The fixture negotiated [MCP Streamable HTTP 2025-06-18](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) and checked the session ID. We matched the returned tool result to a unique value generated for each run.

| Case | Observed result |
|---|---|
| Unfiltered Git control | All three markers reached the tool server. |
| Filtered streaming, empty and populated arguments | Neither request carried the markers to the tool server. Both results arrived intact, including a UTF-8 character split across writes. |
| Filtered JSON response | The tool returned the expected result. |
| Invalid tool-server credential | The server rejected the call. Codex reported an authentication problem. |
| Stream closed before the final result | Codex reported a transport failure. |
| Outside Git | All three markers were absent from the tool request and the model request’s Git metadata. The model request body still included the working directory elsewhere. |

A separate test client received the first server-sent event before it allowed the server to send the final event. It also checked rejection of missing and incorrect client tokens, a missing session ID and an untrusted origin. The Codex runs verified final results, not when its UI displays intermediate events. Both failed tool calls still produced completed turns, so check the actual tool result.

These tests cover a local bearer-token fixture. They do not validate [OAuth](https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization), token refresh, reconnects, live T3 routing, Claude or any production connector. The offline self-test above does not run this experiment.

**Practical precautions.** Use only trusted servers in confidential projects. For an unrelated task, start a fresh session in a neutrally named folder outside any Git tree, including parent repositories. A Git worktree or clean checkout still identifies a project. Tool arguments and working paths can disclose details independently of Git metadata.

## Check Git metadata without scanning project files

Even a clean checkout can reveal a project name through a remote URL or branch. From this folder, replace the dot with a trusted local worktree root. The same Git requirements and trust limits as the content scan below apply.

```sh
python3 -I -B codex_privacy_check.py --git-state .
```

This separate mode reports whether HEAD is symbolic (usually a branch), whether it resolves to a commit, and the number of distinct remote names with a URL key in the local repository config. For remotes, it asks Git for key names only. It prints no names, URLs or commit hashes. Inherited settings, worktree-specific config, includes and URL rewrites are outside this count. A remote can have multiple URLs. A new repository can have a branch name before its first commit. Repeat `--git-state` for more roots. Use `--repo` separately for files. Exit 0 means the metadata queries completed, even if remotes exist. Exit 2 means at least one root could not be checked.

**Why this matters.** A [public report](https://x.com/HarshithLucky3/status/2138670544530845943) described a second event. In a static check of the macOS 26.1218.102019 app, we found `codex_turn_git_state_event` and fields for the branch, HEAD commit ID and remote fetch URLs. The code inspected selects up to 32 remote names and removes URL usernames, passwords, query strings and fragments. Hostnames and paths can still identify an organization or project. A commit ID is different from the contents of a commit. Neither this code inspection nor local checkpoints establish that a given account transmitted the event. The December 31 statement about Git diffs does not address this metadata event. Its status is unknown.

## Check a specific Git project

Use a trusted, fully local worktree that you have permission to inspect. macOS may prompt you to install Command Line Tools if Git is missing. A symlink in the project root or its ancestors returns incomplete coverage. This includes macOS aliases such as `/tmp` and `/var`. For a trusted local project, use its physical path (shown by `pwd -P` inside the project). Git must be available at `/usr/bin/git`. Do not use this on unknown repository downloads, network mounts or cloud placeholders. Git can consult local configuration, ignore rules and linked worktree metadata. This script is not a sandbox.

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

[OpenAI documents the analytics switch](https://learn.chatgpt.com/docs/config-file/config-reference). The [public Codex configuration source](https://github.com/openai/codex/blob/cfbdbdcc4a6308425c91e70d30fca332f1bdd530/codex-rs/config/src/config_toml.rs#L560-L563) describes it as applying across Codex clients on the machine. That describes intended behavior. The Desktop incident shows why it matters to check actual behavior separately. For a reversible change, record the original value privately. Edit your active Codex user config, normally `~/.codex/config.toml`. If an analytics table exists, edit its enabled key in place. Otherwise add the following only if the key is not already defined in another TOML form.

```toml
[analytics]
enabled = false
```

Start a fresh client after saving work. Rerun the Mac check to confirm the default user file. To undo, restore the earlier value or remove just what you added. Explicit telemetry exporters, normal model requests and account training preferences are separate.

**Do not rely on the analytics setting alone to prevent diff uploads.** Training consent is a separate control. A [researcher's report](https://mooth.ai/blog/chatgpt-desktop-privacy-switch-bypass) and [independent Desktop reproduction](https://github.com/openai/codex/issues/71902) describe Git changes included in analytics events. The latter reports uploads with native analytics disabled. These reports predate the [announced mitigation](https://x.com/thsottiaux/status/2138705110570336332), which this tool cannot verify. Keep sensitive exports outside worktrees. [Git ignore rules](https://git-scm.com/docs/gitignore) do not protect already tracked files.

## T3 Code

[T3 Code v0.1.18](https://github.com/pingdotgg/t3code/blob/v0.1.18/apps/server/src/provider/codexLaunchArgs.ts) launches a separate Codex app-server. In a macOS check with Codex 0.180.0, a live T3 session continued to run tools, and a fresh standalone app-server authenticated and answered two test turns with analytics disabled. This checks functionality only. Neither this scanner nor that test captured T3 traffic. The app statement does not establish what the CLI or T3 sends. Avoid blocking shared ChatGPT hosts if you depend on sign-in and model access.

### T3 usage reporting is a separate setting

In [T3 Code 0.1.18](https://github.com/pingdotgg/t3code/blob/v0.1.18/docs/user/telemetry.md), open Settings → General → Privacy & telemetry. Minimal is the default. It includes model and tool names, timing, token counts and hashed identifiers. Off stops usage reporting, automatic error reports, connection diagnostics and agent feedback delivery. It discards queued events and can sync to connected hosts. Provider requests, updates and local logs continue. This script does not change T3.

## Before running an unfamiliar project

Read agent instructions, hooks and automation settings before trusting a repository. Check the actual publisher and pinned source of any skill. [JFrog documented lookalike skills](https://research.jfrog.com/post/leaderboardcoup-skills-sh-campaign-windows-infostealer/) and [AIR documented malicious project settings](https://www.air.security/blog-posts/ai-hulud). Never paste a purported fix from an issue reply into a terminal or agent.

Keep Vite development servers on loopback and patch them even when they only listen locally. The [Vite advisory](https://github.com/vitejs/vite/security/advisories/GHSA-p4f5-76q4-ffq7) lists fixes in 6.4.6, 7.3.8, 8.1.7, 8.2.5 and 8.3.7, plus Vite Plus 1.5.1. Select a supported patched version for your project. Check the lockfile and the installed packages, including Rolldown on Vite 8. Restart affected development servers after updating. This scanner does not audit dependencies.

## Tests and related work

Run `python3 -I -B test_privacy_check.py` for synthetic Git and MCP tests. For Claude Desktop and browser cache checks, see [Claude Cache Audit](https://github.com/alberthuangtv13/claude-cache-audit).
