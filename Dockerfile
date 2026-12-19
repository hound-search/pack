FROM node:26-bookworm AS node
FROM golang:1.27.1-bookworm
COPY --from=node /usr/local/ /usr/local/
ARG PI_VERSION=1.10.0
ARG GH_VERSION=2.108.0
ARG TARGETARCH
ARG DEV_UID=1000
ARG DEV_GID=1000
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash build-essential ca-certificates curl git openssh-client rsync \
    subversion mercurial brz tini python3 \
    && rm -rf /var/lib/apt/lists/* \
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
    && npm install -g @earendil-works/pi-coding-agent@${PI_VERSION} \
    && groupadd --force --gid ${DEV_GID} developer \
    && useradd --create-home --uid ${DEV_UID} --gid ${DEV_GID} --shell /bin/bash developer \
    && mkdir -p /session && chown developer:developer /session
COPY --chmod=755 scripts/hound-run /usr/local/bin/hound-run
COPY --chmod=644 scripts/hound-toolchain.sh /etc/profile.d/hound-toolchain.sh
ENV GOPATH=/home/developer/go
ENV GH_CONFIG_DIR=/factory-auth/gh
ENV PATH=/usr/local/go/bin:/home/developer/go/bin:/usr/local/bin:/usr/bin:/bin
USER developer
WORKDIR /session/source
EXPOSE 6080
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sleep", "infinity"]
