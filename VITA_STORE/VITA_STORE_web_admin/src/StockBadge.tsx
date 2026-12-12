export const LOW_STOCK = 5;

export function StockBadge({ stock }: { stock: number | null }) {
  if (stock === null) return <span className="order-muted">Без учёта</span>;
  if (stock < 0) return <span className="status status-warn">Перепродано: {-stock}</span>;
  if (stock === 0) return <span className="status status-warn">Нет в наличии</span>;
  if (stock <= LOW_STOCK) return <span className="status status-new">Осталось {stock}</span>;
  return <span className="status status-active">{stock} шт.</span>;
}
