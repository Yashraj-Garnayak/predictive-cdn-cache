# The four files you write yourself

Everything else is built. These four files are the Jenkins and Docker parts PSI will ask about, so write them yourself, line by line. Each checklist says what the file must contain and why. Search the official docs for the exact syntax, and ask Claude to review each file once it's written.

Order: 1 → 2 → 3 → 4. Each file builds on the one before it.

---

## 1. `docker-compose.yml`: start every service with one command

It already has `app` (the dashboard). Extend it to run the whole replica.

- [ ] A top-level `name: pcache`. *Why: without it, Compose names the project after the folder, so a deploy from Jenkins' workspace would start a second, clashing set of containers.*
- [ ] **origin**: build from the existing `Dockerfile` (it already contains the CDN code). Set `command:` to `uvicorn pcache.cdn.origin:app --host 0.0.0.0 --port 8090`. Mount `${DATA_DIR:-./data}:/app/data:ro`, and set `PCACHE_TITLES=/app/data/cachemon_titles.csv` and `ORIGIN_REGION=CDN-edge-eag`. Don't publish its port: only the edges talk to it. *Why the `DATA_DIR` variable: when Jenkins runs Compose, `./data` would point at Jenkins' workspace, which has no data, so the deploy passes the real folder on the VM instead.*
- [ ] A **healthcheck on the origin**: `test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8090/health')"]`. *Why Python: the slim image has no curl.*
- [ ] **edge-lru**: same image. Command `uvicorn pcache.cdn.edge:app --host 0.0.0.0 --port 8081`. Env `CACHE_POLICY=LRU` and `ORIGIN_URL=http://origin:8090`. Publish `8081:8081`. Add `depends_on: { origin: { condition: service_healthy } }`. *Why: `origin` works as a host name because Compose's built-in DNS resolves it, and the edge waits until the origin is actually up.*
- [ ] **edge-predictive**: the same, with `CACHE_POLICY=Predictive` on port 8082.
- [ ] **jenkins**:
  - `build: ./jenkins`, ports `8080:8080`, and a named volume for `/var/jenkins_home`.
  - Mount `/var/run/docker.sock`, plus `group_add: ["<docker group id on the VM>"]` (find it with `getent group docker`). *Why: the socket lets Jenkins run `docker compose` to deploy; without the group, it gets "permission denied". It also gives Jenkins root-level power over the host, which is a good honest point to raise in the interview.*
  - `extra_hosts: ["host.docker.internal:host-gateway"]`. *Why: inside the Jenkins container `localhost` is Jenkins itself, so the smoke test reaches the edges through this name instead.*
  - Mount the data folder read-only (for example at `/data`) and set `PCACHE_CSV=/data/requests_hourly.csv`, `PCACHE_TITLES=/data/cachemon_titles.csv` and `DATA_DIR=/home/azureuser/predictive-cdn-cache/data`. *Why: `make replay` needs the data, and the data is not in git.*
  - Env vars for the admin password and the Docker Hub login, taken from `.env`.
- [ ] **Logs**: mount `./logs:/app/logs` on origin and both edges, so every request line lands in `logs/` on the host, where you can `tail -f` it. *If the host folder isn't writable by the container's `app` user, run `chmod 777 logs` once, or use a named volume instead.*
- [ ] `restart: unless-stopped` on everything. *Why: the VM switches off every night, and the containers should come back by themselves after a reboot.*
- [ ] Check it: run `docker compose up -d --build`, then `make smoke`, then `make replay`.

## 2. `jenkins/Dockerfile` + `jenkins/plugins.txt`: a Jenkins image that's ready to use

- [ ] `FROM jenkins/jenkins:lts-jdk17`
- [ ] Switch to `USER root` and `apt-get install` `python3 python3-venv make curl`. Then add Docker's own apt repository and install `docker-ce-cli docker-compose-plugin`. Switch back to `USER jenkins`. *Why: your pipeline runs `make lint`/`make test` (Python) and `docker compose` (deploy). Debian's own `docker.io` package has no `docker compose` plugin.*
- [ ] `plugins.txt`: at least `configuration-as-code`, `workflow-aggregator`, `git`, `github-branch-source`, `job-dsl`, `junit`, `credentials-binding`, `timestamper`. Install them with `jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt`. *Why: plugins are listed in a file, not clicked in the UI, so every rebuild is identical.*
- [ ] Copy `casc.yaml` into the image and point the env variable `CASC_JENKINS_CONFIG` at it.
- [ ] Set `JAVA_OPTS=-Djenkins.install.runSetupWizard=false`. *Why: there's no setup wizard any more, because casc.yaml configures everything.*

## 3. `jenkins/casc.yaml`: Jenkins configured as code (the heart of PSI's job)

- [ ] `jenkins.systemMessage`, so you can see the YAML was loaded.
- [ ] `jenkins.securityRealm.local.users`: an admin user whose password is `${JENKINS_ADMIN_PASSWORD}`, read from an env variable. *Never put the password itself in the file.*
- [ ] `jenkins.authorizationStrategy`: logged-in users can do anything, anonymous users get nothing.
- [ ] `jenkins.numExecutors: 2`
- [ ] `credentials`: a Docker Hub token (`usernamePassword`, both values from env). Add the GitHub token too if your repo is private.
- [ ] `jobs` (Job DSL): one `multibranchPipelineJob('predictive-cdn-cache')` that points at your GitHub repo. Add `triggers { periodicFolderTrigger { interval('5m') } }`. *Why: the job itself is code too, so there's nothing to click. GitHub webhooks can't reach Jenkins because the firewall only lets your IP in, so Jenkins checks the repo every 5 minutes instead.*
- [ ] Check it: delete the Jenkins container (`docker compose rm -sf jenkins`), start it again, and check that the job, user and credentials all come back by themselves. **This is your demo moment.**

## 4. `Jenkinsfile`: the pipeline (Declarative)

Every stage is one `make` command, which keeps the Jenkinsfile short and readable.

- [ ] `pipeline { agent any; options { timestamps(); disableConcurrentBuilds() } }`
- [ ] Stage **Install**: `make install`
- [ ] Stage **Lint**: `make lint`
- [ ] Stage **Test**: `make test`. In `post { always { junit 'reports/junit.xml' } }`, so Jenkins shows a test report.
- [ ] Stage **Build image**: `docker build -t yourname/pcache:${GIT_COMMIT[0..6]} .` *Why: tagging with the commit means every image can be traced back to its code. Write it inside a double-quoted Groovy string (`sh "docker build -t ...:${env.GIT_COMMIT.take(7)} ."`); in single quotes the shell sees `${...}` and fails with "bad substitution".*
- [ ] Stage **Push**: `when { branch 'master' }`. Use `withCredentials([usernamePassword(...)])`, then `docker login` and `docker push`. *Why: pull-request branches get tested, but never published.*
- [ ] Stage **Deploy**: `when { branch 'master' }`. Run `docker compose up -d --build origin edge-lru edge-predictive`, with `DATA_DIR` set to the data folder on the VM.
- [ ] Stage **Smoke test**: `make smoke HOST=host.docker.internal`, then `make replay HOST=host.docker.internal`. *Why: the replay fails the build if an edge stops matching the in-memory policy run on the same requests. That's an automated check that the deploy really works.*
- [ ] `post { failure { echo ... } }` (add an email or Slack step later if you like).
- [ ] Bonus (from PSI's "nice to have"): move Install/Lint/Test into a shared library, in `vars/pythonCi.groovy`.

Once all four work, your CV line is true.
