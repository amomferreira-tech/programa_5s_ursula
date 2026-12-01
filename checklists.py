"""Critérios propostos na conversa consolidada do Programa 5S (01/12/2026).
ATENÇÃO: critérios e perguntas-chave precisam de validação operacional/HSE antes do lançamento.
"""

AREAS = {
    "Inbound": {
        "label": "Inbound · Line Haul / First Mile",
        "key": 4,
        "questions": [
            "A área de recebimento mantém apenas materiais, equipamentos e volumes necessários à operação?",
            "Buffers, grids e áreas de Stage In estão identificados e sendo utilizados conforme o padrão?",
            "Unitizadores e equipamentos estão posicionados na sequência e no local definidos para a operação?",
            "Os volumes são direcionados ao grid correto conforme a orientação do PDA?",
            "Os unitizadores estão identificados de forma que permita distinguir corretamente os grids, incluindo as identificações verde/azul?",
            "A área, os equipamentos e o entorno estão livres de resíduos e materiais soltos que atrapalhem a operação?",
            "O FIFO é respeitado na movimentação dos volumes?",
            "Os volumes estão acondicionados conforme o padrão de tamanho e destino aplicável (saco/Java, scuttle, termoplástica ou pallet)?",
            "Os scuttles/carrinhos estão posicionados com a abertura voltada para a esteira, conforme o padrão?",
            "Desvios, danos ou anomalias identificados durante o recebimento são sinalizados e encaminhados para tratativa?",
        ],
    },
    "Processamento": {
        "label": "Processamento · Esteiras A/B/C / Termoplástica",
        "key": 10,
        "questions": [
            "Há somente materiais e equipamentos necessários ao processamento na área de trabalho?",
            "Os scuttles de indução estão posicionados corretamente, com a abertura voltada para a operação e a etiqueta visível para cima?",
            "Os volumes são separados para o destino/endereço correto, mantendo a organização prevista no posto?",
            "Os pacotes estão organizados no unitizador sem bloquear a identificação ou dificultar a retirada?",
            "Esteiras, postos e entorno estão livres de resíduos e materiais que possam interferir no fluxo?",
            "No packing, todos os pacotes são escaneados e vinculados ao scuttle ou saco correspondente?",
            "Os volumes estão acomodados conforme o padrão de unitização — regulares nas laterais e irregulares no centro, quando aplicável?",
            "Scuttles, sacos e pallets estão fechados/estabilizados conforme o padrão (stretch, lacre laranja ou carga uniforme)?",
            "Pacotes não coletados são tratados pelo responsável definido (\"goleiro\"), sem permanecerem indevidamente no fluxo?",
            "Esteiras, acessos e circulação estão livres de obstruções ou condições que ofereçam risco à operação?",
        ],
    },
    "Outbound": {
        "label": "Outbound · Stage Out / Expedição",
        "key": 7,
        "questions": [
            "A área mantém apenas materiais e equipamentos necessários à expedição?",
            "Ruas e áreas de Stage Out estão identificadas e os volumes/scuttles estão posicionados conforme o padrão?",
            "O FIFO é respeitado na organização e retirada dos volumes para carregamento?",
            "A TO é escaneada antes do carregamento?",
            "A carga é organizada conforme o perfil definido para o veículo?",
            "Scuttles são validados antes do endereçamento, e os que estiverem inseguros ou com risco de danificar volumes retornam à esteira para correção?",
            "A estabilidade e a condição do scuttle/carga são verificadas, incluindo stretch, base/pallet e os padrões específicos para latas de tinta?",
            "A chave e o controle de fechamento das portas são realizados antes da saída do caminhão?",
            "Volumes de transbordo seguem diretamente para Outbound e são atribuídos no SPX, sem passar por Processing?",
            "A circulação, os acessos e as rotas de expedição estão livres de obstruções ou condições de risco?",
        ],
    },
}

SENSOS = ["Utilização", "Ordenação", "Limpeza", "Padronização", "Disciplina"]
AUDIT_TYPES = ["diagnostico", "preparatoria", "oficial", "cruzada"]
SCORING = [
    "Não atende",
    "Atende muito pouco",
    "Atende parcialmente",
    "Atende com pequenos desvios",
    "Atende integralmente",
]
