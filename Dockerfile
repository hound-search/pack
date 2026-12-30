FROM node:26-bookworm AS node
FROM golang:1.27.1-bookworm
COPY --from=node /usr/local/ /usr/local/
ARG PI_VERSION=latest
ARG CHROME_DEVTOOLS_MCP_VERSION=1.10.1
ARG GH_VERSION=2.108.0
ARG GH_STACK_VERSION=0.3.0
ARG TARGETARCH
ARG DEV_UID=1000
ARG DEV_GID=1000
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash build-essential ca-certificates curl fd-find git jq openssh-client ripgrep rsync \
    subversion mercurial brz tini python3 vim chromium fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && ln -s /usr/bin/fdfind /usr/local/bin/fd \
    && archive="gh_${GH_VERSION}_linux_${TARGETARCH}.tar.gz" \
    && curl -fsSL "https://github.com/cli/cli/releases/download/v${GH_VERSION}/${archive}" -o "/tmp/${archive}" \
    && curl -fsSL "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_checksums.txt" -o /tmp/gh-checksums.txt \
    && awk -v name="${archive}" '$2 == name {print}' /tmp/gh-checksums.txt > /tmp/gh-selected-checksum.txt \
    && test -s /tmp/gh-selected-checksum.txt \
    && (cd /tmp && sha256sum -c gh-selected-checksum.txt) \
    && tar -xzf "/tmp/${archive}" --strip-components=1 -C /usr/local "gh_${GH_VERSION}_linux_${TARGETARCH}/bin/gh" \
    && rm -f "/tmp/${archive}" /tmp/gh-checksums.txt /tmp/gh-selected-checksum.txt \
    && git config --system credential.https://github.com.helper '!gh auth git-credential' \
    && git config --system credential.https://gist.github.com.helper '!gh auth git-credential' \
    && npm install -g @earendil-works/pi-coding-agent@${PI_VERSION} chrome-devtools-mcp@${CHROME_DEVTOOLS_MCP_VERSION} \
    && groupadd --force --gid ${DEV_GID} developer \
    && useradd --create-home --uid ${DEV_UID} --gid ${DEV_GID} --shell /bin/bash developer \
    && mkdir -p /session && chown developer:developer /session
# Install the Linux binary in the image, outside the shared credential mount.
# Digests correspond to the pinned gh-stack v0.3.0 release assets.
RUN case "${TARGETARCH}" in \
      amd64) gh_stack_sha256=957e822cfa7e435cd84a297cd96c419b58e51e3ac58be249762c24bd9e45099b ;; \
      arm64) gh_stack_sha256=803ec91eeba9b2ac38827e299a79830fe75ca7284f0c28d60e6a2704bb34ed13 ;; \
      *) echo "Unsupported gh-stack architecture: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && mkdir -p /opt/gh-stack /home/developer/.local/share/gh/extensions \
    && curl -fsSL "https://github.com/github/gh-stack/releases/download/v${GH_STACK_VERSION}/linux-${TARGETARCH}" -o /opt/gh-stack/gh-stack \
    && printf '%s  %s\n' "${gh_stack_sha256}" /opt/gh-stack/gh-stack | sha256sum -c - \
    && chmod 755 /opt/gh-stack/gh-stack \
    && ln -s /opt/gh-stack /home/developer/.local/share/gh/extensions/gh-stack \
    && chown -R developer:developer /home/developer/.local
COPY --chmod=755 scripts/hound-run /usr/local/bin/hound-run
COPY --chmod=644 scripts/hound-toolchain.sh /etc/profile.d/hound-toolchain.sh
ENV GOPATH=/home/developer/go
ENV GH_CONFIG_DIR=/pack-auth/gh
ENV XDG_DATA_HOME=/home/developer/.local/share
ENV PATH=/home/developer/.local/bin:/usr/local/go/bin:/home/developer/go/bin:/usr/local/bin:/usr/bin:/bin
USER developer
RUN gh stack --help > /dev/null && gh stack alias && gs --help > /dev/null \
    && fd --version && rg --version && jq --version && vim --version \
    && chromium --version && chrome-devtools-mcp --version && pi mcp --help
WORKDIR /session/source
EXPOSE 6080
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sleep", "infinity"]
