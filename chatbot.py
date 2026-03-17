from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage
from pinecone import Pinecone, ServerlessSpec
from dotenv import load_dotenv
import os
import time

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL")
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
INDEX_NAME = "ecommerce-agent"

# Initialize Pinecone
pc = Pinecone(api_key=PINECONE_API_KEY)

# Create index if not exists
if INDEX_NAME not in [i.name for i in pc.list_indexes()]:
    pc.create_index(
        name=INDEX_NAME,
        dimension=1536,
        metric="cosine",
        spec=ServerlessSpec(cloud="aws", region="us-east-1")
    )
    time.sleep(5)

index = pc.Index(INDEX_NAME)

# Initialize embeddings
embeddings = OpenAIEmbeddings(
    openai_api_base=OPENROUTER_BASE_URL,
    openai_api_key=OPENROUTER_API_KEY,
    model="openai/text-embedding-3-small"
)

# Initialize LLM
llm = ChatOpenAI(
    openai_api_base=OPENROUTER_BASE_URL,
    openai_api_key=OPENROUTER_API_KEY,
    model_name="arcee-ai/trinity-mini:free"
)

# Load product catalog
def load_catalog(pdf_path: str):
    loader = PyPDFLoader(pdf_path)
    pages = loader.load()
    
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=100
    )
    chunks = splitter.split_documents(pages)
    texts = [chunk.page_content for chunk in chunks]
    embeddings_list = embeddings.embed_documents(texts)
    
    vectors = []
    for i, (text, embedding) in enumerate(zip(texts, embeddings_list)):
        vectors.append({
            "id": f"product_{i}",
            "values": embedding,
            "metadata": {"text": text}
        })
    
    batch_size = 100
    for i in range(0, len(vectors), batch_size):
        batch = vectors[i:i+batch_size]
        index.upsert(vectors=batch)
    
    return len(chunks)

# Get AI response
def get_response(question: str, business_name: str = "our store"):
    question_embedding = embeddings.embed_query(question)
    
    results = index.query(
        vector=question_embedding,
        top_k=3,
        include_metadata=True
    )
    
    context = "\n".join([match.metadata["text"] for match in results.matches])
    
    messages = [
        SystemMessage(content=f"""You are a helpful customer support assistant for {business_name}.
        Answer customer questions based on the product catalog below.
        Be friendly, helpful and concise.
        If you don't know the answer, politely say so and suggest contacting support.
        
        Product Catalog:
        {context}"""),
        HumanMessage(content=question)
    ]
    
    response = llm.invoke(messages)
    return response.content