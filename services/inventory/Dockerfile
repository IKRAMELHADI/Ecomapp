# Dockerfile pour Inventory - Spring Boot 4.1.0, Java 21
FROM eclipse-temurin:21-jdk-alpine AS builder

WORKDIR /app

# Copier le wrapper Maven et les fichiers de config
COPY --chmod=0755 mvnw .
COPY .mvn .mvn
COPY pom.xml .

# Télécharger les dépendances (cache layer)
RUN sed -i 's/\r$//' mvnw && chmod +x mvnw && ./mvnw -B -ntp compile

# Copier le code source
COPY src src

# Builder le JAR (sans tests - les tests tournent en CI séparément)
RUN ./mvnw -B -ntp package -DskipTests

# ============================================================
# Runtime stage
# ============================================================
FROM eclipse-temurin:21-jre-alpine

WORKDIR /app

# Créer un utilisateur non-root
RUN addgroup -g 1000 -S appgroup && \
    adduser -u 1000 -S appuser -G appgroup

# Copier le JAR depuis le builder
COPY --from=builder /app/target/inventory-*-app.jar app.jar

# Changer propriétaire
RUN chown appuser:appgroup app.jar

USER appuser

# Exposer le port
EXPOSE 8081

# Variables d'environnement par défaut (surchargées par docker-compose)
ENV INVENTORY_HOST=0.0.0.0 \
    INVENTORY_PORT=8081 \
    INVENTORY_DB_URL=jdbc:postgresql://postgres:5432/aquasave \
    INVENTORY_DB_USER=inventory_service

# Point d'entrée
ENTRYPOINT ["java", "-jar", "app.jar"]
