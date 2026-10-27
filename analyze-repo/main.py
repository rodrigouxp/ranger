from agent import Agent
from repository import Repository

repo = Repository(root_dir="../nestjs-project/ecommerce/")

# Substitua pela sua chave real do groq
agent = Agent(
    key="chave_do_groq_aqui",
    repository=repo,
    model="openai/gpt-oss-120b" 
)

resultado = agent.run_agent(
    "Faça uma engenharia reversa deste projeto. Documente a estrutura de pastas, encontre possíveis design patterns e descreva o propósito de cada arquivo e explique como eles se relacionam."
)

print(resultado)