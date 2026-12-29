from langchain_core.prompts.chat import (
    ChatPromptTemplate,
    HumanMessagePromptTemplate,
    SystemMessagePromptTemplate,
)
from langchain_core.prompts.prompt import PromptTemplate

from langchain_classic.chains.prompt_selector import (
    ConditionalPromptSelector,
    is_chat_model,
)

question_prompt_template = """Use the following portion of a long document to see if any of the text is relevant to answer the question.
Return any relevant text verbatim.
{context}
Question: {question}
Relevant text, if any:"""  # noqa: E501
QUESTION_PROMPT = PromptTemplate(
    template=question_prompt_template, input_variables=["context", "question"]
)
system_template = """Use the following portion of a long document to see if any of the text is relevant to answer the question.
Return any relevant text verbatim.
______________________
{context}"""  # noqa: E501
messages = [
    SystemMessagePromptTemplate.from_template(system_template),
    HumanMessagePromptTemplate.from_template("{question}"),
]
CHAT_QUESTION_PROMPT = ChatPromptTemplate.from_messages(messages)


QUESTION_PROMPT_SELECTOR = ConditionalPromptSelector(
    default_prompt=QUESTION_PROMPT, conditionals=[(is_chat_model, CHAT_QUESTION_PROMPT)]
)

combine_prompt_template = """Given the following extracted parts of a long document and a question, create a final answer.
If you don't know the answer, just say that you don't know. Don't try to make up an answer.

QUESTION: Which state/country's law governs the interpretation of the contract?
=========
Content: Content: The quarterly logistics report shows stable delivery times across all regions. Warehouse utilization improved by four percent compared to the previous quarter.

The procurement team completed the annual supplier review and renewed contracts with eleven of the twelve key vendors.

Content: Content: The technical documentation describes the standard operating procedure for the data pipeline. Each stage validates its input before processing and records the result in the audit log.

Content: Content: The summary of the department meeting notes that the budget request was approved without changes. The next review is scheduled for the end of the quarter.
=========
FINAL ANSWER: This Agreement is governed by English law.

QUESTION: What did the president say about Michael Jackson?
=========
Content: Content: The quarterly logistics report shows stable delivery times across all regions. Warehouse utilization improved by four percent compared to the previous quarter.

The procurement team completed the annual supplier review and renewed contracts with eleven of the twelve key vendors.

Content: Content: The technical documentation describes the standard operating procedure for the data pipeline. Each stage validates its input before processing and records the result in the audit log.

Content: Content: The summary of the department meeting notes that the budget request was approved without changes. The next review is scheduled for the end of the quarter.

Content: Content: The quarterly logistics report shows stable delivery times across all regions. Warehouse utilization improved by four percent compared to the previous quarter.

The procurement team completed the annual supplier review and renewed contracts with eleven of the twelve key vendors.
=========
FINAL ANSWER: The president did not mention Michael Jackson.

QUESTION: {question}
=========
{summaries}
=========
FINAL ANSWER:"""  # noqa: E501
COMBINE_PROMPT = PromptTemplate(
    template=combine_prompt_template, input_variables=["summaries", "question"]
)

system_template = """Given the following extracted parts of a long document and a question, create a final answer.
If you don't know the answer, just say that you don't know. Don't try to make up an answer.
______________________
{summaries}"""  # noqa: E501
messages = [
    SystemMessagePromptTemplate.from_template(system_template),
    HumanMessagePromptTemplate.from_template("{question}"),
]
CHAT_COMBINE_PROMPT = ChatPromptTemplate.from_messages(messages)


COMBINE_PROMPT_SELECTOR = ConditionalPromptSelector(
    default_prompt=COMBINE_PROMPT, conditionals=[(is_chat_model, CHAT_COMBINE_PROMPT)]
)
