import { Button, Popover } from "antd";
import Decimal from "decimal.js";
import { Link } from "react-router-dom";
import type { Part } from "@/api/types";
import { formatQuantity } from "@/shared/quantity";

const qty = (value: string) => formatQuantity(value).replace(".", ",");
type Place = NonNullable<Part["stock"]>["locations"][number];

function placeName(place: Place) {
  switch (place.kind) {
    case "unplaced":
      return "Без размещения";
    case "quarantine":
      return "Карантин";
    case "repair":
      return "В ремонте";
    default:
      return place.code;
  }
}

export function FreeStock({ part, compact = false }: { part: Part; compact?: boolean }) {
  if (!part.stock) return null;
  const { available, quantity } = part.stock;
  const below = new Decimal(available).lt(part.min_stock);
  const empty = new Decimal(available).isZero();
  return (
    <div className="catalog-free">
      <strong className={empty ? "is-empty" : below ? "is-low" : "is-free"}>
        {compact ? "Свободно " : ""}
        {qty(available)} {part.unit}
      </strong>
      {!new Decimal(quantity).eq(available) && (
        <span>
          Всего {qty(quantity)} {part.unit}
        </span>
      )}
      {below && (
        <span className="is-low">
          Мин. {qty(part.min_stock)} {part.unit}
        </span>
      )}
    </div>
  );
}

function PlaceLink({ place, full = false }: { place: Place; full?: boolean }) {
  return (
    <div className="catalog-place">
      <Link to={"/stock/locations/" + place.id} title={place.warehouse + " / " + place.code}>
        {full ? place.warehouse + " / " : ""}
        {placeName(place)}
      </Link>
      <span>
        {qty(place.available)}
        {!new Decimal(place.available).eq(place.quantity) ? " из " + qty(place.quantity) : ""}
      </span>
    </div>
  );
}

export function PartLocations({ part }: { part: Part }) {
  if (!part.stock) return null;
  const locations = [...part.stock.locations].sort((a, b) =>
    new Decimal(b.available).cmp(a.available),
  );
  if (!locations.length) return <span className="catalog-muted">Нет остатков</span>;
  const multipleWarehouses = new Set(locations.map((loc) => loc.warehouse)).size > 1;
  return (
    <div className="catalog-places">
      {locations.slice(0, 2).map((place) => (
        <PlaceLink key={place.id} place={place} full={multipleWarehouses} />
      ))}
      {locations.length > 2 && (
        <Popover
          trigger="click"
          title="По местам хранения"
          content={
            <div className="catalog-all-places">
              {locations.map((place) => (
                <PlaceLink key={place.id} place={place} full />
              ))}
            </div>
          }
        >
          <Button type="link" size="small">
            Все адреса ({locations.length})
          </Button>
        </Popover>
      )}
    </div>
  );
}
