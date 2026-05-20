FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV TERM=xterm

RUN apt-get update && apt-get install -y \
    sudo git python3 python3-pip python3-dev \
    build-essential ccache g++ gawk make wget \
    libtool libxml2-dev libxslt1-dev \
    python3-setuptools python3-numpy python3-pyparsing \
    python3-psutil python3-yaml python3-serial \
    python3-matplotlib python3-scipy \
    lsb-release tzdata curl && \
    rm -rf /var/lib/apt/lists/*

RUN pip3 install \
    future lxml pymavlink pyserial MAVProxy \
    pexpect geocoder "empy==3.3.4" ptyprocess dronecan

RUN useradd -ms /bin/bash ardupilot && \
    echo "ardupilot ALL=(ALL) NOPASSWD:ALL" >> /etc/sudoers

USER ardupilot
WORKDIR /home/ardupilot

RUN git clone --depth 1 --branch Copter-4.5.7 \
    https://github.com/ArduPilot/ardupilot.git && \
    cd ardupilot && \
    git submodule update --init --recursive

WORKDIR /home/ardupilot/ardupilot

ENV PATH="/home/ardupilot/.local/bin:/home/ardupilot/ardupilot/Tools/autotest:${PATH}"

RUN ./waf configure --board sitl && ./waf copter

COPY --chown=ardupilot:ardupilot start.sh /home/ardupilot/start.sh
RUN chmod +x /home/ardupilot/start.sh

EXPOSE 5760/tcp

EXPOSE 14550/udp
EXPOSE 14551/udp

CMD ["/home/ardupilot/start.sh"]