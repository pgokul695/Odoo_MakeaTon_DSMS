import "@fontsource-variable/inter";
import "@fontsource-variable/outfit";
import "./style.css";
export const metadata = {
  title: "FirstGear · Driving school",
  referrer: "no-referrer",
};
const initialize = `(()=>{let choice="system",density="comfortable",motion="system";try{choice=localStorage.getItem("theme")||choice;density=localStorage.getItem("density")||density;motion=localStorage.getItem("reduced_motion")||motion}catch{} const d=document.documentElement;d.dataset.theme=choice==="system"?matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light":choice;d.dataset.density=density;d.dataset.motion=motion==="system"?(matchMedia("(prefers-reduced-motion: reduce)").matches?"reduce":"no-preference"):motion})()`;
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
