FROM nginx:1.28-alpine
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 AUTH_HOST=auth-service GOALS_HOST=goals-service
COPY templates /etc/nginx/templates
COPY public /usr/share/nginx/html
