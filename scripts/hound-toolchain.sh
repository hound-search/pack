# Debian login shells reset PATH in /etc/profile. Restore the Go toolchain and
# the development user's Go-installed commands after that reset.
export GOPATH="${GOPATH:-/home/developer/go}"
export PATH="/usr/local/go/bin:${GOPATH}/bin:${PATH}"
