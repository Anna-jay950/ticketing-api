from dotenv import load_dotenv
import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]

engine = create_engine(DATABASE_URL, hide_parameters=True)

class Base(DeclarativeBase):
  pass

def get_session():
  with Session(engine) as session:
    yield session