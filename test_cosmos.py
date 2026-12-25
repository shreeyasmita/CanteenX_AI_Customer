import os
from dotenv import load_dotenv
from azure.cosmos import CosmosClient

load_dotenv()

endpoint = os.getenv("COSMOS_ENDPOINT")
key = os.getenv("COSMOS_KEY")

try:
    client = CosmosClient(endpoint, credential=key)

    database = client.get_database_client("CanteenXDB")
    container = database.get_container_client("Orders")

    print("Connected to Azure Cosmos DB!")
    print("Database:", database.id)
    print("Container:", container.id)

except Exception as e:
    print("Connection failed:", e)