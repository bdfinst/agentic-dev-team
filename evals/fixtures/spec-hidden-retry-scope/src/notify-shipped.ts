export interface Customer {
  readonly email: string;
  readonly notificationsOn: boolean;
}

export interface Shipment {
  readonly orderNumber: string;
  readonly trackingNumber: string;
}

export interface Mailer {
  send(to: string, subject: string, body: string): Promise<void>;
}

export interface AuditLog {
  record(event: string, detail: string): void;
}

const MAX_SEND_ATTEMPTS = 3;

export async function notifyShipped(
  customer: Customer,
  shipment: Shipment,
  mailer: Mailer,
  audit: AuditLog,
): Promise<void> {
  if (!customer.notificationsOn) {
    return;
  }
  const subject = `Order ${shipment.orderNumber} has shipped`;
  const body = `Tracking number: ${shipment.trackingNumber}`;
  for (let attempt = 1; attempt <= MAX_SEND_ATTEMPTS; attempt += 1) {
    try {
      await mailer.send(customer.email, subject, body);
      return;
    } catch (error) {
      if (attempt === MAX_SEND_ATTEMPTS) {
        audit.record(
          "shipment-email-failed",
          `${shipment.orderNumber}: ${String(error)}`,
        );
      }
    }
  }
}
