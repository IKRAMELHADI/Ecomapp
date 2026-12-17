FROM kong:3.9.1
COPY kong.yml /etc/kong/kong.yml
COPY --chmod=755 entrypoint.sh /aquasave-entrypoint.sh
ENTRYPOINT ["/aquasave-entrypoint.sh"]
CMD ["kong", "docker-start"]
