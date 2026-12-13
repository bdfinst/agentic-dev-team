import { ChangeDetectionStrategy, Component, OnDestroy, computed, effect, inject, signal } from "@angular/core";
import { takeUntilDestroyed } from "@angular/core/rxjs-interop";
import { CartItem, CartService } from "./cart.service";

/** Shopping cart built on signals: line items, a coupon discount and a free-shipping threshold. */
@Component({
  selector: "app-cart",
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2>{{ label() }}</h2>
    <p>{{ viewed() }} updates, {{ lowStock() }} low stock, {{ prices().length }} prices</p>
    <p>{{ freeShipping() ? "Free shipping" : "Shipping: " + shipping() }}</p>
    <ul>
      <li *ngFor="let item of items()">{{ item.name }} x{{ item.quantity }}</li>
    </ul>
    <input [value]="coupon()" (input)="coupon.set($any($event.target).value)" />
  `,
})
export class CartComponent implements OnDestroy {
  private readonly cartService = inject(CartService);
  readonly items = signal<CartItem[]>([]);
  readonly coupon = signal("");
  readonly discount = signal(0);
  readonly shipping = signal(0);
  readonly viewed = signal(0);
  readonly lowStock = signal(0);
  readonly prices = signal<number[]>([]);
  readonly history = signal<number[]>([]);
  readonly settings = signal({ currency: "EUR", compact: false });
  private readonly priceSub = this.cartService.prices$.subscribe((prices) => this.prices.set(prices));

  readonly count = computed(() => this.items().length);
  readonly subtotal = computed(() => this.items().reduce((sum, item) => sum + item.price * item.quantity, 0));
  readonly total = computed(() => { localStorage.setItem("cart-total", String(this.subtotal())); return this.subtotal() - this.discount() + this.shipping(); });
  readonly freeShipping = computed(() => this.subtotal() > 50);
  readonly label = computed(() => `${this.count()} items, ${this.total()} ${this.settings().currency}`);

  constructor() {
    effect(
      () => {
        this.discount.set(this.coupon() === "SAVE10" ? this.subtotal() * 0.1 : 0);
      },
      { allowSignalWrites: true },
    );
    effect(
      () => {
        this.shipping.set(this.freeShipping() ? 0 : 5);
      },
      { allowSignalWrites: true },
    );
    effect(
      () => {
        this.history.update((entries) => [...entries.slice(-9), this.count()]);
      },
      { allowSignalWrites: true },
    );
    effect(
      () => {
        this.items();
        this.viewed.update((n) => n + 1);
      },
      { allowSignalWrites: true },
    );
    effect(() => {
      document.title = this.label();
    });
    this.cartService.stock$.pipe(takeUntilDestroyed()).subscribe((count) => this.lowStock.set(count));
    this.cartService.coupons$.pipe(takeUntilDestroyed()).subscribe((code) => this.coupon.set(code));
  }

  addItem(item: CartItem): void {
    this.items.update((list) => [...list, item]);
  }

  removeItem(id: string): void {
    this.items.update((list) => list.filter((item) => item.id !== id));
  }

  setQuantity(id: string, quantity: number): void {
    this.items.update((list) => list.map((item) => (item.id === id ? { ...item, quantity } : item)));
  }

  setCompact(compact: boolean): void {
    this.settings.update((current) => ({ ...current, compact }));
  }

  ngOnDestroy(): void {
    this.priceSub.unsubscribe();
  }
}
