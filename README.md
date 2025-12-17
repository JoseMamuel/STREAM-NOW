# 🚀 Aplicación Multibase de Datos: StreamFlix

Aplicación RESTful con persistencia políglota que gestiona usuarios, catálogo de películas y tendencias utilizando tres motores de base de datos simultáneos.

## 📋 Requisitos Cumplidos
1. **Multibase de Datos:** PostgreSQL (Relacional), MongoDB (NoSQL), Redis (Clave-Valor).
2. **Métodos HTTP:** GET, POST, PATCH, DELETE.
3. **Borrado Lógico:** Los registros no se eliminan físicamente, se marcan como `is_deleted` o inactivos.
4. **Arquitectura:** Contenedorizada con Docker.

## 🛠️ Tecnologías
* Python (FastAPI)
* Docker & Docker Compose
* PostgreSQL
* MongoDB
* Redis

## ⚙️ Instalación y Ejecución

**Requisito previo:** Tener instalado Docker Desktop.

1. Clonar el repositorio:
   ```bash
   git clone <URL_DE_TU_REPO>
   cd <NOMBRE_CARPETA>