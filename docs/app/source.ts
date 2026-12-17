import { defineDocs } from "fumadocs-mdx/macro";
import { loader } from "fumadocs-core/source";

const docs = defineDocs({ docs: { async: false } });
export const source = loader({ baseUrl: "/", source: docs.toFumadocsSource() });
