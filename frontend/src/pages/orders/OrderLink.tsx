import { Link, useLocation, useNavigate, type LinkProps } from "react-router-dom";

export function OrderLink(props: LinkProps) {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <Link
      {...props}
      onClick={(event) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
          return;
        event.preventDefault();
        void navigate(props.to, {
          state: {
            from: location.pathname + location.search,
            top: window.scrollY,
            left: document.getElementById("orders-board")?.scrollLeft,
          },
        });
      }}
    />
  );
}

export function OrderBackLink() {
  const { state } = useLocation();
  const from =
    typeof state?.from === "string" && /^\/orders(?:\/issue)?(?:\?|$)/.test(state.from)
      ? state.from
      : "/orders";
  return (
    <Link to={from} state={{ top: state?.top, left: state?.left }}>
      {from.startsWith("/orders/issue") ? "← К выдаче" : "← К списку заказов"}
    </Link>
  );
}
