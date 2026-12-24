FROM solr:9.8

COPY entrypoint.sh /usr/local/bin/skilldrift-solr-entrypoint.sh
RUN chmod +x /usr/local/bin/skilldrift-solr-entrypoint.sh

EXPOSE 8983

CMD ["/usr/local/bin/skilldrift-solr-entrypoint.sh"]
