# astra35 = astra34 + вырезан политический текст из example-промптов langchain_classic
FROM aso9864/langflow-v2:1.0.29-astra34
USER root
COPY map_reduce_prompt.py /app/.venv/lib/python3.13/site-packages/langchain_classic/chains/qa_with_sources/map_reduce_prompt.py
COPY stuff_prompt.py /app/.venv/lib/python3.13/site-packages/langchain_classic/chains/qa_with_sources/stuff_prompt.py
COPY qa_map_reduce_prompt.py /app/.venv/lib/python3.13/site-packages/langchain_classic/chains/question_answering/map_reduce_prompt.py
RUN /app/.venv/bin/python -c "from langchain_classic.chains.qa_with_sources import map_reduce_prompt, stuff_prompt; from langchain_classic.chains.question_answering import map_reduce_prompt as m2; print('imports ok')"
USER user
