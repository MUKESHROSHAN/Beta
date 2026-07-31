FROM nginx:alpine

# Remove default configuration
RUN rm /etc/nginx/conf.d/default.conf

# Copy custom configuration
COPY questforge.conf /etc/nginx/conf.d/questforge.conf
