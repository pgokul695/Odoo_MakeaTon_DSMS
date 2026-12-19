import "@fontsource-variable/inter";
import "@fontsource-variable/outfit";
import "./style.css";
export const metadata = {
  title: "FirstGear · Driving school",
  referrer: "no-referrer",
};
const initialize = `(()=>{let choice="system";try{choice=localStorage.getItem("theme")||choice}catch{} document.documentElement.dataset.theme=choice==="system"?matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light":choice})()`;
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: initialize }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
