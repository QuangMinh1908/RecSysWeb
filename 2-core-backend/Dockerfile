FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /app
COPY pom.xml .
RUN mvn -B -q dependency:go-offline
COPY src src
RUN mvn -B -q package

FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /app/target/core-backend-*.jar app.jar
# Giới hạn bộ nhớ và JIT cho gói 512 MB / 0.1 CPU
ENV JAVA_TOOL_OPTIONS="-Xmx192m -XX:MaxMetaspaceSize=160m -XX:+UseSerialGC -XX:TieredStopAtLevel=1 -Xss512k"
CMD ["sh", "-c", "exec java -jar app.jar --server.port=${PORT:-8080}"]
