import "./style.css";

export const metadata = { title: "서울 관광 데이터", description: "관광 체류·소비 강도와 검색 관심도" };

export default function Layout({ children }) {
  return <html lang="ko"><body>{children}</body></html>;
}
