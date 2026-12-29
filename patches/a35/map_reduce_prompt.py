from langchain_core.prompts import PromptTemplate

question_prompt_template = """Use the following portion of a long document to see if any of the text is relevant to answer the question.
Return any relevant text verbatim.
{context}
Question: {question}
Relevant text, if any:"""  # noqa: E501
QUESTION_PROMPT = PromptTemplate(
    template=question_prompt_template, input_variables=["context", "question"]
)

combine_prompt_template = """Given the following extracted parts of a long document and a question, create a final answer with references ("SOURCES").
If you don't know the answer, just say that you don't know. Don't try to make up an answer.
ALWAYS return a "SOURCES" part in your answer.

QUESTION: Which state/country's law governs the interpretation of the contract?
=========
Content: Content: The quarterly logistics report shows stable delivery times across all regions. Warehouse utilization improved by four percent compared to the previous quarter.

The procurement team completed the annual supplier review and renewed contracts with eleven of the twelve key vendors.
Source: 28-pl
Content: Content: The technical documentation describes the standard operating procedure for the data pipeline. Each stage validates its input before processing and records the result in the audit log.
Source: 30-pl
Content: Content: The summary of the department meeting notes that the budget request was approved without changes. The next review is scheduled for the end of the quarter.
Source: 4-pl
=========
FINAL ANSWER: This Agreement is governed by English law.
SOURCES: 28-pl

QUESTION: What did the president say about Michael Jackson?
=========
Content: Content: The quarterly logistics report shows stable delivery times across all regions. Warehouse utilization improved by four percent compared to the previous quarter.

The procurement team completed the annual supplier review and renewed contracts with eleven of the twelve key vendors.
Source: 0-pl
Content: Content: The technical documentation describes the standard operating procedure for the data pipeline. Each stage validates its input before processing and records the result in the audit log.
Source: 24-pl
Content: Content: The summary of the department meeting notes that the budget request was approved without changes. The next review is scheduled for the end of the quarter.
Source: 5-pl
Content: Content: The quarterly logistics report shows stable delivery times across all regions. Warehouse utilization improved by four percent compared to the previous quarter.

The procurement team completed the annual supplier review and renewed contracts with eleven of the twelve key vendors.
Source: 34-pl
=========
FINAL ANSWER: The president did not mention Michael Jackson.
SOURCES:

QUESTION: {question}
=========
{summaries}
=========
FINAL ANSWER:"""  # noqa: E501
COMBINE_PROMPT = PromptTemplate(
    template=combine_prompt_template, input_variables=["summaries", "question"]
)

EXAMPLE_PROMPT = PromptTemplate(
    template="Content: {page_content}\nSource: {source}",
    input_variables=["page_content", "source"],
)
