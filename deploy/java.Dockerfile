FROM ubuntu:24.04 AS build
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jdk-headless maven && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY feature-server feature-server
COPY rs-engine rs-engine
COPY feeder feeder
RUN --mount=type=cache,target=/root/.m2 cd feature-server && mvn -B -ntp -DskipTests package
RUN --mount=type=cache,target=/root/.m2 cd rs-engine && mvn -B -ntp -DskipTests package
RUN --mount=type=cache,target=/root/.m2 cd feeder && mvn -B -ntp -DskipTests package
FROM ubuntu:24.04 AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless && rm -rf /var/lib/apt/lists/*
FROM runtime AS engine
WORKDIR /app
COPY --from=build /src/rs-engine/target/rs-engine-1.0-SNAPSHOT.jar /app/service.jar
ENTRYPOINT ["java", "-jar", "/app/service.jar"]
FROM runtime AS feature
WORKDIR /app
COPY --from=build /src/feature-server/feature-service/target/feature-service-1.0-SNAPSHOT.jar /app/service.jar
ENTRYPOINT ["java", "-jar", "/app/service.jar"]
FROM runtime AS init
RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/feature-server/feature-service/target/feature-service-1.0-SNAPSHOT.jar /app/feature.jar
COPY --from=build /src/feeder/target/feeder-1.0-SNAPSHOT.jar /app/feeder.jar
COPY feeder/es /app/es
COPY feeder/milvus /app/milvus
COPY recommender-systems/sample-data /data
COPY recommender-systems/deploy/init.py /app/init.py
ENTRYPOINT ["python3", "/app/init.py"]
