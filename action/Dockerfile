FROM python:3.11-slim

# GitHub builds this image on every run of the action, so pin sfmon to the
# release this action was cut with: `uses: mcarvin8/sfmon@v6` must never pick
# up a later major version. release-please bumps the pin with each release.
# x-release-please-start-version
ARG SFMON_REQUIREMENT=sfmon==7.1.0
# x-release-please-end
RUN pip install --no-cache-dir "$SFMON_REQUIREMENT"

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
