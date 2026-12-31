# 项目协作约定

## Git 提交与推送

- 完成用户要求的修改并验证后，仅在用户明确要求时提交和推送。
- 只暂存与当前任务相关的文件，不提交无关或未跟踪文件。
- 提交后使用以下非交互方式直接推送到 `main`，不要使用需要页面点击同意或交互确认的推送方式：

```bash
GIT_TERMINAL_PROMPT=0 git push origin main
```

- 若推送偶发超时，可直接重试；必要时使用：

```bash
GIT_TRACE=1 timeout 60 GIT_TERMINAL_PROMPT=0 git push origin main
```

- 若 HTTPS 推送卡在 `askpass` 或超时，改用 SSH 443 非交互推送，避免触发页面确认：

```bash
GIT_SSH_COMMAND='ssh -o BatchMode=yes -o StrictHostKeyChecking=no -p 443' git push ssh://git@ssh.github.com:443/hbpc002/address-inquiry-rate-report.git main
```

- 推送前检查 `git status --short`，推送后确认提交哈希与远端分支已更新。
