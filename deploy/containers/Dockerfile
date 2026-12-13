FROM python:3.12.13-slim-bookworm@sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2

ARG DEBIAN_SNAPSHOT=20261001T000000Z
ENV DEBIAN_FRONTEND=noninteractive
RUN printf 'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/%s bookworm main\ndeb [check-valid-until=no] https://snapshot.debian.org/archive/debian-security/%s bookworm-security main\n' "$DEBIAN_SNAPSHOT" "$DEBIAN_SNAPSHOT" > /etc/apt/sources.list \
    && rm -f /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=3 update \
    && apt-get install -y --no-install-recommends \
       texlive-xetex texlive-latex-extra texlive-fonts-recommended \
       texlive-lang-chinese fonts-noto-cjk poppler-utils \
    && dpkg-query -W > /opt/researchpilot-system-packages.txt \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.lock /opt/researchpilot-requirements.lock
RUN python -m pip install --no-cache-dir --require-hashes -r /opt/researchpilot-requirements.lock \
    && python -m pip freeze > /opt/researchpilot-python-packages.txt
COPY runner.py /opt/researchpilot-runner.py
LABEL org.researchpilot.execution-policy="cpu-offline-v1"
ENV MPLBACKEND=Agg PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
    HOME=/tmp XDG_CACHE_HOME=/tmp/cache MPLCONFIGDIR=/tmp/matplotlib \
    TEXMFVAR=/tmp/texmf-var TEXMFCONFIG=/tmp/texmf-config \
    openin_any=p openout_any=p shell_escape=f
USER 65534:65534
WORKDIR /work
CMD ["sleep", "infinity"]
