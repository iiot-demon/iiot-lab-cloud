FROM nodered/node-red:4.1.18-18
COPY --chown=node-red:node-red flows.json /opt/iiot/flows.json
COPY --chown=node-red:node-red flows.json /data/flows.json
COPY --chown=node-red:node-red sync-flows.js /opt/iiot/sync-flows.js
# Secure scenario uses immutable, image-owned public configuration scripts.
COPY --chown=node-red:node-red --chmod=0444 secure-start.js secure-settings.js /opt/iiot/
