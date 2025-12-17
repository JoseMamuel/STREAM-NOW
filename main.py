from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional
import psycopg2
import pymongo
import redis


app = FastAPI(
    title="StreamFlix - API Políglota",
    description="API con Borrado Lógico y Persistencia Políglota (Postgres, Mongo, Redis)",
    version="Final"
)

# MODELOS DE DATOS

class User(BaseModel):
    email: str
    full_name: str
    is_active: bool = True # Por defecto activo

class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    is_active: Optional[bool] = None

class Movie(BaseModel):
    title: str
    genre: str
    year: int
    is_deleted: bool = False # Campo para borrado lógico

class MovieUpdate(BaseModel):
    genre: Optional[str] = None
    year: Optional[int] = None

class WatchlistItem(BaseModel):
    email: str
    movie_title: str
    note: str = None
    is_deleted: bool = False

class TrendingUpdate(BaseModel):
    views: int
# ================= CONEXIONES =================

# 1. PostgreSQL
pg_conn = None
cursor = None
try:
    pg_conn = psycopg2.connect(host="db", database="streamdb", user="streamuser", password="streampassword")
    cursor = pg_conn.cursor()
    # Agregamos columna is_deleted para borrado lógico
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS subscribers (
            email VARCHAR(255) PRIMARY KEY,
            full_name VARCHAR(255),
            is_active BOOLEAN DEFAULT TRUE,
            is_deleted BOOLEAN DEFAULT FALSE 
        );
    """)
    pg_conn.commit()
    print("[INFO] PostgreSQL Conectado")
except Exception as e:
    print(f"[ERROR] PostgreSQL: {e}")

# 2. MongoDB
try:
    mongo_client = pymongo.MongoClient("mongodb://mongo:27017/")
    db = mongo_client["streamflix_catalog"]
    movies_collection = db["movies"]
    watchlist_collection = db["watchlist"]
    print("[INFO] MongoDB Conectado")
except Exception as e:
    print(f"[ERROR] MongoDB: {e}")

# 3. Redis
try:
    r = redis.Redis(host='redis', port=6379, decode_responses=True)
    print("[INFO] Redis Conectado")
except Exception as e:
    print(f"[ERROR] Redis: {e}")


# ================= RECURSO 1: USUARIOS (PostgreSQL) =================

@app.post("/subscribe/", tags=["1. Usuarios (Postgres)"])
def create_subscription(user: User):
    # Imprimimos en consola para ver qué está pasando (DEBUG)
    print(f"[DEBUG] Intentando registrar: {user.email}")
    
    # 1. Buscamos si existe
    cursor.execute("SELECT * FROM subscribers WHERE email = %s", (user.email,))
    existing_user = cursor.fetchone()

    try:
        if existing_user:
            print("[DEBUG] ¡Usuario encontrado! Reactivando...")
            # CASO A: Existe -> UPDATE
            cursor.execute("""
                UPDATE subscribers 
                SET full_name = %s, is_active = %s, is_deleted = FALSE 
                WHERE email = %s
            """, (user.full_name, user.is_active, user.email))
            pg_conn.commit()
            return {"message": f"Usuario {user.email} reactivado exitosamente."}
        else:
            print("[DEBUG] Usuario nuevo. Creando...")
            # CASO B: No existe -> INSERT
            cursor.execute("""
                INSERT INTO subscribers (email, full_name, is_active, is_deleted) 
                VALUES (%s, %s, %s, FALSE)
            """, (user.email, user.full_name, user.is_active))
            pg_conn.commit()
            return {"message": "Usuario registrado exitosamente"}
            
    except Exception as e:
        print(f"[ERROR] {e}")
        pg_conn.rollback()
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/subscribe/", tags=["1. Usuarios (Postgres)"])
def get_subscribers():
    # FILTRO: Solo traemos los que NO están borrados logicamente (is_deleted = FALSE)
    cursor.execute("SELECT email, full_name, is_active FROM subscribers WHERE is_deleted = FALSE")
    users = cursor.fetchall()
    return [{"email": u[0], "full_name": u[1], "is_active": u[2]} for u in users]

@app.patch("/subscribe/{email}", tags=["1. Usuarios (Postgres)"])
def update_subscriber(email: str, user: UserUpdate):
    # PATCH: Actualización parcial
    if user.full_name:
        cursor.execute("UPDATE subscribers SET full_name = %s WHERE email = %s AND is_deleted = FALSE", (user.full_name, email))
    if user.is_active is not None:
        cursor.execute("UPDATE subscribers SET is_active = %s WHERE email = %s AND is_deleted = FALSE", (user.is_active, email))
    pg_conn.commit()
    return {"message": "Usuario actualizado"}

@app.delete("/subscribe/{email}", tags=["1. Usuarios (Postgres)"])
def delete_subscriber(email: str):
    # BORRADO LÓGICO: No usamos DELETE, usamos UPDATE para marcarlo como borrado
    cursor.execute("UPDATE subscribers SET is_deleted = TRUE WHERE email = %s", (email,))
    pg_conn.commit()
    return {"message": f"Usuario {email} eliminado lógicamente (soft delete)"}


# ================= RECURSO 2: CATÁLOGO (MongoDB) =================

@app.post("/movies/", tags=["2. Películas (Mongo)"])
def add_movie(movie: Movie):
    """
    Agrega una película nueva. 
    Evita duplicados por título y reactiva películas borradas.
    """
    # 1. Buscamos si ya existe una película con ESE título exacto
    existing_movie = movies_collection.find_one({"title": movie.title})

    if existing_movie:
        # Si existe, revisamos si estaba borrada o activa
        if existing_movie.get("is_deleted") is True:
            # CASO A: Estaba borrada -> La reactivamos y actualizamos datos
            movies_collection.update_one(
                {"title": movie.title},
                {"$set": {"is_deleted": False, "genre": movie.genre, "year": movie.year}}
            )
            return {"message": f"La película '{movie.title}' estaba en la papelera y ha sido RECUPERADA."}
        else:
            # CASO B: Ya existe y está activa -> Error (No dejamos crearla)
            raise HTTPException(status_code=400, detail=f"La película '{movie.title}' ya existe en el catálogo.")

    # 2. Si NO existe, la creamos nueva
    movie_dict = movie.dict()
    movie_dict["is_deleted"] = False
    
    result = movies_collection.insert_one(movie_dict)
    
    # Truco visual: Convertimos el ID raro de Mongo a texto para ver el JSON bonito
    movie_dict["_id"] = str(result.inserted_id)
    
    return {"message": "Película agregada exitosamente", "movie": movie_dict}

@app.get("/movies/", tags=["2. Películas (Mongo)"])
def list_movies():
    # FILTRO: is_deleted debe ser False o no existir
    filter_query = {"is_deleted": {"$ne": True}} 
    movies = []
    for m in movies_collection.find(filter_query):
        m["_id"] = str(m["_id"])
        movies.append(m)
    return movies

@app.patch("/movies/{title}", tags=["2. Películas (Mongo)"])
def update_movie(title: str, movie: MovieUpdate):
    update_data = {k: v for k, v in movie.dict().items() if v is not None}
    movies_collection.update_one({"title": title}, {"$set": update_data})
    return {"message": "Película actualizada"}

@app.delete("/movies/{title}", tags=["2. Películas (Mongo)"])
def delete_movie(title: str):
    # BORRADO LÓGICO: Solo cambiamos el campo is_deleted a True
    result = movies_collection.update_one({"title": title}, {"$set": {"is_deleted": True}})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Película no encontrada")
    return {"message": "Película eliminada lógicamente"}


# ================= RECURSO 3: WATCHLIST (MongoDB) =================


@app.get("/watchlist/{email}", tags=["3. Mi Lista (Mongo)"])
def get_watchlist(email: str):
    items = []
    # Solo mostramos items no borrados
    for w in watchlist_collection.find({"email": email, "is_deleted": {"$ne": True}}):
        items.append({"movie": w["movie_title"], "note": w.get("note")})
    return items

@app.delete("/watchlist/{email}/{movie_title}", tags=["3. Mi Lista (Mongo)"])
def soft_delete_watchlist(email: str, movie_title: str):
    # Borrado Lógico
    watchlist_collection.update_one(
        {"email": email, "movie_title": movie_title}, 
        {"$set": {"is_deleted": True}}
    )
    return {"message": "Eliminado de la lista (Lógico)"}


# ================= RECURSO 4: TENDENCIAS (Redis) =================

@app.get("/trending/", tags=["4. Tendencias (Redis)"])
def get_trending():
    keys = r.keys("*")
    return [{"movie": k, "views": int(r.get(k))} for k in keys]

@app.post("/play/{movie}", tags=["4. Tendencias (Redis)"])
def play_movie(movie: str):
    r.incr(movie)
    return {"msg": "Reproduciendo"}

@app.patch("/trending/{movie_title}", tags=["4. Tendencias (Redis)"])
def update_trending_count(movie_title: str, item: TrendingUpdate):
    """
    PATCH: Actualiza manualmente el contador de vistas de una película.
    Útil para corregir datos o migrar contadores.
    """

    if not r.exists(movie_title):
        raise HTTPException(status_code=404, detail="Esta película no está en tendencias")
    
    r.set(movie_title, item.views)
    
    return {"message": f"Contador de '{movie_title}' actualizado a {item.views} vistas"}

@app.delete("/trending/{movie}", tags=["4. Tendencias (Redis)"])
def reset_counter(movie: str):
    r.delete(movie) 
    return {"msg": "Contador reiniciado"}