FROM public.ecr.aws/lambda/python:3.12

WORKDIR ${LAMBDA_TASK_ROOT}

RUN pip install --no-cache-dir \
    ortools==9.15.6755 \
    numpy==2.5.5 \
    boto3==1.37.0

COPY solver/ ${LAMBDA_TASK_ROOT}/solver/
COPY lambdas/solve/handler.py ${LAMBDA_TASK_ROOT}/handler.py

CMD ["handler.lambda_handler"]
