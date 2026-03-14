# SECRETARIA MAANAIM - Sistema de Controle Patrimonial

Aplicação web local em Python para controle patrimonial da igreja, com interface em Streamlit e banco SQLite.

## Funcionalidades já entregues

- Dashboard gerencial
- Cadastro de patrimônio
- Entrada de patrimônio com geração automática de código
- Edição de patrimônio
- Upload de anexos
- Histórico de movimentações
- Transferência com geração de Termo de Responsabilidade em PDF
- Baixa patrimonial
- Relatórios em PDF e Excel
- Configurações auxiliares
- Importação inicial de planilha `.xlsx`

## Estrutura

```text
secretaria_maanaim/
├── app.py
├── requirements.txt
├── README.md
├── patrimonio.db                # criado automaticamente na primeira execução
├── anexos/
├── exports/
│   ├── excel/
│   └── pdf/
└── termos/
```

## Como executar no Windows

### 1. Instale o Python
Use Python 3.11 ou superior.

### 2. Abra o Prompt de Comando na pasta do projeto

### 3. Instale as dependências

```bash
pip install -r requirements.txt
```

### 4. Execute o sistema

```bash
streamlit run app.py
```

O navegador abrirá automaticamente com a aplicação.

## Observações

- Os anexos ficam salvos na pasta `anexos/`.
- O banco local é `patrimonio.db`.
- Os termos de transferência são salvos em `termos/`.
- As exportações ficam em `exports/`.
- A importação da planilha pode ser feita em **Configurações > Importação inicial**.

## Próximas melhorias sugeridas

- Tela de login com senha
- Exclusão lógica de anexos
- Relatório com fotos embutidas
- Backup automático do banco
- Empacotamento em `.exe`
- Impressão direta de etiquetas patrimoniais
- QR Code por item

## Gerar executável e instalador no Windows

### 1. Gerar o executável

Na pasta do projeto, execute:

```bat
build_windows.bat
```

Isso cria o executável em `dist\app.exe`.

### 2. Gerar o instalador

Instale o Inno Setup e abra o arquivo `installer.iss`.

Depois clique em **Build > Compile**.

O instalador final será gerado na pasta `output\`.

### 3. Onde os dados ficam salvos no Windows

Ao instalar no Windows, o sistema passa a salvar banco, anexos, termos e exportações em:

```text
%LOCALAPPDATA%\SecretariaMaanaim
```
