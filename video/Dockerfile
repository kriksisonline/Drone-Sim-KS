FROM alpine:3.19

RUN apk add --no-cache ffmpeg

ARG MEDIAMTX_VERSION=v1.9.1
RUN wget -q https://github.com/bluenviron/mediamtx/releases/download/${MEDIAMTX_VERSION}/mediamtx_${MEDIAMTX_VERSION}_linux_amd64.tar.gz \
    -O /tmp/mediamtx.tar.gz && \
    tar -xzf /tmp/mediamtx.tar.gz -C /usr/local/bin mediamtx && \
    rm /tmp/mediamtx.tar.gz

COPY mediamtx.yml /etc/mediamtx.yml

EXPOSE 8554
EXPOSE 8888

CMD ["sh", "-c", "\
  mediamtx /etc/mediamtx.yml & \
  sleep 3 && \
  until ffmpeg -re \
    -f lavfi -i testsrc2=size=1280x720:rate=25 \
    -f lavfi -i sine=frequency=440:sample_rate=44100 \
    -c:v libx264 -preset ultrafast -tune zerolatency \
    -b:v 1000k -g 50 \
    -c:a aac -b:a 64k \
    -f rtsp -rtsp_transport tcp \
    rtsp://localhost:8554/drone; \
  do echo 'FFmpeg failed, retrying in 2s...'; sleep 2; done"]