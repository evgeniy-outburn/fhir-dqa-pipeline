FROM eclipse-temurin:17-jre
ARG SYNTHEA_VERSION=v3.3.0
ADD https://github.com/synthetichealth/synthea/releases/download/${SYNTHEA_VERSION}/synthea-with-dependencies.jar /opt/synthea/synthea.jar
WORKDIR /opt/synthea
ENTRYPOINT ["java", "-Xmx2g", "-jar", "/opt/synthea/synthea.jar"]
