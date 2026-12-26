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
          },
        });
      }}
    />
  );
}

export function OrderBackLink() {
  const { state } = useLocation();
  const home = typeof state?.from === "string" && /^\/(?:\?|$)/.test(state.from);
  const from =
    typeof state?.from === "string" && (home || /^\/orders(?:\/issue)?(?:\?|$)/.test(state.from))
      ? state.from
      : "/orders";
  return (
    <Link to={from} state={{ top: state?.top }}>
      {home
        ? "← В мастерскую"
        : from.startsWith("/orders/issue")
          ? "← К выдаче"
          : "← К списку заказов"}
    </Link>
  );
}
