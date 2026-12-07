import { useRouter } from "next/router";

export default function Login() {
  const router = useRouter();
  return <button onClick={() => router.push("/")}>Sign in</button>;
}
