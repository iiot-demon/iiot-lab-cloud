FROM nodered/node-red:4.1.18-18
# On FIRST creation of the named /data volume, Docker seeds versioned flows.
# Subsequently the volume persists edits; use Node-RED editor import for updates.
COPY --chown=node-red:node-red flows.json /data/flows.json
