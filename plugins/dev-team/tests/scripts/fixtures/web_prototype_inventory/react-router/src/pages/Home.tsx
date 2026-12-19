import { Link } from "react-router-dom";

export default function Home() {
  return <Link to="/orders/42?tab=items">Order 42</Link>;
}
