import { notFound } from "next/navigation";
import { Examples } from "./Examples";

/** All design parts with made-up data. Only on your own computer: npm run dev, then open /design */
export default function DesignPage() {
  if (process.env.NODE_ENV === "production") notFound();
  return <Examples />;
}
