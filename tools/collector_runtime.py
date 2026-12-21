"""Private checkout helpers. Diagnostics remain on the ephemeral runner."""
import json
import subprocess


def configure_publisher(repo):
    # The website repository has no automatic GitHub Actions. Normal commit
    # messages also allow its Cloudflare Pages deployment to proceed normally.
    git(repo, "config", "user.name", "github-actions[bot]")
    git(repo, "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))



def run(repo, args, log, env=None):
    with log.open("ab") as output:
        return subprocess.run(
            args, cwd=repo, env=env, stdout=output, stderr=output,
            check=False,
        ).returncode



def git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ).stdout.strip()



def clean_ephemeral_checkout(repo, publish_enabled):
    # This checkout exists only for a disposable hosted-runner job.
    if publish_enabled:
        git(repo, "fetch", "origin", "main")
        git(repo, "reset", "--hard", "origin/main")
    else:
        git(repo, "reset", "--hard", "HEAD")
    git(repo, "clean", "-fd", "--", "data/")

