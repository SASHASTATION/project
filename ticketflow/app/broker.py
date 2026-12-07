import pika

from app.config import AMQP_URL, INFERENCE_QUEUE, TRAINING_QUEUE


def connection():
    params = pika.URLParameters(AMQP_URL)
    params.heartbeat = 600
    params.blocked_connection_timeout = 15
    params.socket_timeout = 10
    params.connection_attempts = 1
    return pika.BlockingConnection(params)


def topology(channel):
    channel.exchange_declare(exchange="ticketflow.dlx", exchange_type="direct", durable=True)
    for queue in [INFERENCE_QUEUE, TRAINING_QUEUE]:
        channel.queue_declare(queue=queue + ".dead", durable=True)
        channel.queue_bind(exchange="ticketflow.dlx", queue=queue + ".dead", routing_key=queue)
        channel.queue_declare(queue=queue, durable=True, arguments={
            "x-dead-letter-exchange": "ticketflow.dlx", "x-dead-letter-routing-key": queue})


def publish(channel, event):
    channel.basic_publish(exchange="", routing_key=event["queue"],
                          body=str(event["aggregate_id"]).encode(), mandatory=True,
                          properties=pika.BasicProperties(delivery_mode=2,
                                                         message_id=str(event["id"])))
