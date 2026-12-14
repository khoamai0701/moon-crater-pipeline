from huggingface_hub import HfApi


def main() -> None:
    api = HfApi()
    files = api.list_repo_files("mvdelibas/ay-krater-lro-wac-robbins-v1", repo_type="dataset")
    for f in sorted(files):
        print(f)


if __name__ == "__main__":
    main()
