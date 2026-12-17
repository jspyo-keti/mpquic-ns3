FROM ubuntu:22.04

# Toolchain image mpquic-ns3:1.2 for the MPQUIC code base (ns-3.33-dev tree, waf build) from the WNS3 2023 paper
# "A Multipath Extension to the QUIC Module for ns-3". Build (from the folder holding this file):
#   docker build -t mpquic-ns3:1.2 .
ENV DEBIAN_FRONTEND=noninteractive \
    TZ=Asia/Seoul \
    MPQUIC_HOME=/workspace/mpquic

# Plain-HTTP apt downloads got corrupted inside docker build on our network (Hash Sum mismatch):
# bootstrap ca-certificates, then switch to an HTTPS mirror.
RUN echo 'Acquire::Retries "10";' > /etc/apt/apt.conf.d/80-retries \
    && apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && sed -i 's|http://archive.ubuntu.com|https://mirror.kakao.com|g; s|http://security.ubuntu.com|https://mirror.kakao.com|g' \
        /etc/apt/sources.list

# Prerequisites from the repo README (Ubuntu 22.04) + tools for running/plotting experiments
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential g++ python3 python3-dev python3-pip git \
        libeigen3-dev libsqlite3-dev libxml2-dev libgsl-dev pkg-config \
        python3-pandas python3-numpy python3-matplotlib font-manager \
        jupyter-notebook python3-nbconvert python3-ipykernel \
        gdb vim nano wget curl tzdata tmux fontconfig \
    && rm -rf /var/lib/apt/lists/*

# Times New Roman for the paper-style figures is not redistributable: the lab image copies times*.ttf from
# C:\Windows\Fonts here (COPY fonts/ /usr/local/share/fonts/times/ && fc-cache -f). Without it the figures
# fall back to another serif font (paper_figs.py prints a warning).

# tmux defaults used for long experiment runs
RUN printf 'set -g mouse on\nset -g history-limit 50000\n' > /root/.tmux.conf

# Toolchain-only image: the source tree lives in the bind-mounted workspace (/workspace/mpquic)
RUN mkdir -p /workspace
WORKDIR /workspace
CMD ["sleep", "infinity"]
